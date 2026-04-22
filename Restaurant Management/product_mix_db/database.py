import sqlite3
import json
import os
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, List, Dict, Tuple, Any
from dataclasses import dataclass
import logging

logger = logging.getLogger(__name__)

# Get database path
DB_DIR = Path(__file__).parent
DB_PATH = DB_DIR / "product_mix.db"


class ProductMixDB:
    """Manages product mix database operations"""

    def __init__(self, db_path: Path = None):
        self.db_path = db_path or DB_PATH
        self.connection_pool = None

    @contextmanager
    def get_connection(self):
        """Get database connection with WAL mode enabled"""
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row

        # Enable WAL mode for better concurrency
        conn.execute("PRAGMA journal_mode=WAL")
        # Enable foreign keys
        conn.execute("PRAGMA foreign_keys=ON")

        try:
            yield conn
            conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error(f"Database error: {e}")
            raise
        finally:
            conn.close()

    def init_db(self):
        """Initialize database schema"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            # Create tables
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS product_categories (
                    category_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category_name TEXT NOT NULL UNIQUE,
                    case_quantity INTEGER NOT NULL,
                    is_weight_based BOOLEAN DEFAULT 0,
                    oz_per_piece REAL,
                    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS products (
                    product_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_name TEXT NOT NULL,
                    category_id INTEGER NOT NULL,
                    multiplier REAL NOT NULL,
                    is_active BOOLEAN DEFAULT 1,
                    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (category_id) REFERENCES product_categories(category_id),
                    UNIQUE(product_name, category_id)
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS daily_product_mix (
                    mix_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    date DATE NOT NULL,
                    product_id INTEGER NOT NULL,
                    category_id INTEGER NOT NULL,
                    quantity_sold REAL NOT NULL,
                    revenue REAL,
                    cost REAL,
                    unit_price REAL,
                    location_id TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (product_id) REFERENCES products(product_id),
                    FOREIGN KEY (category_id) REFERENCES product_categories(category_id),
                    UNIQUE(date, product_id, location_id)
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS import_runs (
                    import_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    import_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    filename TEXT NOT NULL,
                    num_records_imported INTEGER,
                    num_errors INTEGER DEFAULT 0,
                    error_details TEXT,
                    import_source TEXT DEFAULT 'excel'
                )
            ''')

            cursor.execute('''
                CREATE TABLE IF NOT EXISTS product_trends (
                    trend_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    product_id INTEGER NOT NULL,
                    date DATE NOT NULL,
                    total_quantity REAL,
                    total_revenue REAL,
                    avg_unit_price REAL,
                    days_since_last_sale INTEGER,
                    calculated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (product_id) REFERENCES products(product_id),
                    UNIQUE(product_id, date)
                )
            ''')

            # Create indexes
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_daily_mix_date ON daily_product_mix(date)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_daily_mix_product ON daily_product_mix(product_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_daily_mix_category ON daily_product_mix(category_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_daily_mix_location ON daily_product_mix(location_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_trends_product_date ON product_trends(product_id, date)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_products_active ON products(is_active)')

            conn.commit()
            logger.info(f"Database initialized at {self.db_path}")

    def add_category(self, category_name: str, case_quantity: int,
                    is_weight_based: bool = False, oz_per_piece: Optional[float] = None) -> int:
        """Add a product category"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute('''
                    INSERT INTO product_categories
                    (category_name, case_quantity, is_weight_based, oz_per_piece)
                    VALUES (?, ?, ?, ?)
                ''', (category_name, case_quantity, is_weight_based, oz_per_piece))
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                logger.warning(f"Category '{category_name}' already exists")
                # Return existing category_id
                cursor.execute('SELECT category_id FROM product_categories WHERE category_name = ?',
                             (category_name,))
                row = cursor.fetchone()
                return row[0] if row else None

    def add_product(self, product_name: str, category_id: int, multiplier: float) -> int:
        """Add a product or return existing product_id"""
        with self.get_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute('''
                    INSERT INTO products (product_name, category_id, multiplier)
                    VALUES (?, ?, ?)
                ''', (product_name, category_id, multiplier))
                return cursor.lastrowid
            except sqlite3.IntegrityError:
                logger.debug(f"Product '{product_name}' already exists in category {category_id}")
                cursor.execute('''
                    SELECT product_id FROM products
                    WHERE product_name = ? AND category_id = ?
                ''', (product_name, category_id))
                row = cursor.fetchone()
                return row[0] if row else None

    def bulk_insert_daily_mix(self, records: List[Dict], import_filename: str,
                             location_id: Optional[str] = None) -> Dict[str, Any]:
        """
        Bulk insert daily product mix records

        Args:
            records: List of dicts with keys: date, category_id, product_name,
                    quantity_sold, revenue (optional), cost (optional)
            import_filename: Source filename for tracking
            location_id: Optional location identifier

        Returns:
            Dict with results: imported_count, error_count, error_details
        """
        result = {
            'imported_count': 0,
            'error_count': 0,
            'error_details': [],
            'import_id': None
        }

        with self.get_connection() as conn:
            cursor = conn.cursor()

            try:
                # Start transaction
                cursor.execute('BEGIN TRANSACTION')

                for idx, record in enumerate(records):
                    try:
                        # Validate required fields
                        if not all(k in record for k in ['date', 'category_id', 'product_name', 'quantity_sold']):
                            raise ValueError("Missing required fields")

                        # Get or create product
                        product_id = self.add_product(
                            record['product_name'],
                            record['category_id'],
                            record.get('multiplier', 1.0)
                        )

                        if not product_id:
                            raise ValueError(f"Failed to get/create product {record['product_name']}")

                        # Insert or update daily mix
                        cursor.execute('''
                            INSERT INTO daily_product_mix
                            (date, product_id, category_id, quantity_sold, revenue, cost, unit_price, location_id)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                            ON CONFLICT(date, product_id, location_id) DO UPDATE SET
                                quantity_sold = excluded.quantity_sold,
                                revenue = excluded.revenue,
                                cost = excluded.cost,
                                unit_price = excluded.unit_price,
                                updated_at = CURRENT_TIMESTAMP
                        ''', (
                            record['date'],
                            product_id,
                            record['category_id'],
                            record['quantity_sold'],
                            record.get('revenue'),
                            record.get('cost'),
                            record.get('unit_price'),
                            location_id
                        ))

                        result['imported_count'] += 1

                    except Exception as e:
                        result['error_count'] += 1
                        error_msg = f"Row {idx}: {str(e)}"
                        result['error_details'].append(error_msg)
                        logger.warning(error_msg)

                # Create import run record
                cursor.execute('''
                    INSERT INTO import_runs
                    (filename, num_records_imported, num_errors, error_details)
                    VALUES (?, ?, ?, ?)
                ''', (
                    import_filename,
                    result['imported_count'],
                    result['error_count'],
                    json.dumps(result['error_details']) if result['error_details'] else None
                ))

                result['import_id'] = cursor.lastrowid
                conn.commit()
                logger.info(f"Imported {result['imported_count']} records from {import_filename}")

            except Exception as e:
                conn.rollback()
                result['error_count'] += 1
                result['error_details'].append(f"Transaction failed: {str(e)}")
                logger.error(f"Bulk import failed: {e}")

        return result

    def get_product_movement(self, product_id: int, start_date: str,
                            end_date: str, location_id: Optional[str] = None) -> List[Dict]:
        """Get product movement history for a date range"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            query = '''
                SELECT
                    date, product_id, quantity_sold, revenue, cost, unit_price, location_id
                FROM daily_product_mix
                WHERE product_id = ? AND date BETWEEN ? AND ?
            '''
            params = [product_id, start_date, end_date]

            if location_id:
                query += ' AND location_id = ?'
                params.append(location_id)

            query += ' ORDER BY date'

            cursor.execute(query, params)
            rows = cursor.fetchall()

            return [dict(row) for row in rows]

    def get_category_summary(self, category_id: int, start_date: str,
                            end_date: str, location_id: Optional[str] = None) -> Dict:
        """Get category summary for a date range"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            query = '''
                SELECT
                    category_id,
                    COUNT(DISTINCT date) as days_with_sales,
                    SUM(quantity_sold) as total_quantity,
                    SUM(revenue) as total_revenue,
                    AVG(quantity_sold) as avg_daily_quantity,
                    MAX(quantity_sold) as max_daily_quantity,
                    MIN(quantity_sold) as min_daily_quantity
                FROM daily_product_mix
                WHERE category_id = ? AND date BETWEEN ? AND ?
            '''
            params = [category_id, start_date, end_date]

            if location_id:
                query += ' AND location_id = ?'
                params.append(location_id)

            cursor.execute(query, params)
            row = cursor.fetchone()

            return dict(row) if row else None

    def get_products_by_category(self, category_id: int, active_only: bool = True) -> List[Dict]:
        """Get all products in a category"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            query = 'SELECT * FROM products WHERE category_id = ?'
            params = [category_id]

            if active_only:
                query += ' AND is_active = 1'

            query += ' ORDER BY product_name'

            cursor.execute(query, params)
            rows = cursor.fetchall()

            return [dict(row) for row in rows]

    def get_trending_products(self, start_date: str, end_date: str,
                             limit: int = 10, location_id: Optional[str] = None) -> List[Dict]:
        """Get top selling products by revenue for a date range"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            query = '''
                SELECT
                    p.product_id, p.product_name, c.category_name,
                    SUM(d.quantity_sold) as total_qty,
                    SUM(d.revenue) as total_revenue,
                    COUNT(DISTINCT d.date) as sales_days
                FROM daily_product_mix d
                JOIN products p ON d.product_id = p.product_id
                JOIN product_categories c ON d.category_id = c.category_id
                WHERE d.date BETWEEN ? AND ?
            '''
            params = [start_date, end_date]

            if location_id:
                query += ' AND d.location_id = ?'
                params.append(location_id)

            query += '''
                GROUP BY p.product_id
                ORDER BY total_revenue DESC
                LIMIT ?
            '''
            params.append(limit)

            cursor.execute(query, params)
            rows = cursor.fetchall()

            return [dict(row) for row in rows]

    def get_import_history(self, limit: int = 50) -> List[Dict]:
        """Get recent import runs"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute('''
                SELECT * FROM import_runs
                ORDER BY import_date DESC
                LIMIT ?
            ''', (limit,))

            rows = cursor.fetchall()
            return [dict(row) for row in rows]

    def get_import_details(self, import_id: int) -> Optional[Dict]:
        """Get details for a specific import run"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute('''
                SELECT * FROM import_runs WHERE import_id = ?
            ''', (import_id,))

            row = cursor.fetchone()
            if row:
                result = dict(row)
                # Parse error_details JSON
                if result.get('error_details'):
                    result['error_details'] = json.loads(result['error_details'])
                return result
            return None

    def get_daily_snapshot(self, date: str, location_id: Optional[str] = None) -> List[Dict]:
        """Get all products for a specific date"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            query = '''
                SELECT
                    d.mix_id, d.date, p.product_name, c.category_name,
                    d.quantity_sold, d.revenue, d.cost, d.unit_price
                FROM daily_product_mix d
                JOIN products p ON d.product_id = p.product_id
                JOIN product_categories c ON d.category_id = c.category_id
                WHERE d.date = ?
            '''
            params = [date]

            if location_id:
                query += ' AND d.location_id = ?'
                params.append(location_id)

            query += ' ORDER BY c.category_name, p.product_name'

            cursor.execute(query, params)
            rows = cursor.fetchall()

            return [dict(row) for row in rows]

    def get_all_categories(self) -> List[Dict]:
        """Get all product categories"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute('SELECT * FROM product_categories ORDER BY category_name')
            rows = cursor.fetchall()

            return [dict(row) for row in rows]

    def get_category_details(self, category_id: int) -> Optional[Dict]:
        """Get details for a specific category"""
        with self.get_connection() as conn:
            cursor = conn.cursor()

            cursor.execute('SELECT * FROM product_categories WHERE category_id = ?', (category_id,))
            row = cursor.fetchone()

            return dict(row) if row else None


# Initialize database with categories from productmixextraction.py
def init_default_categories(db: ProductMixDB):
    """Initialize database with default product categories"""

    categories = {
        "Chicken Wings": {
            "case_quantity": 250,
            "is_weight_based": False
        },
        "Beef Cutlets": {
            "case_quantity": 28,
            "is_weight_based": False
        },
        "Chicken Boneless": {
            "case_quantity": 40,
            "is_weight_based": True,
            "oz_per_piece": 1.3
        },
        "Chicken Breast 6oz": {
            "case_quantity": 53,
            "is_weight_based": False
        },
        "Burger Patties": {
            "case_quantity": 40,
            "is_weight_based": True,
            "oz_per_piece": 5.28
        },
        "Ribeye Roll": {
            "case_quantity": 70,
            "is_weight_based": True,
            "oz_per_piece": 8
        },
        "Shrimp 41 - 50 (Small)": {
            "case_quantity": 460,
            "is_weight_based": False
        },
        "Shrimp 16 - 20 (Large)": {
            "case_quantity": 180,
            "is_weight_based": False
        },
        "Catfish": {
            "case_quantity": 48,
            "is_weight_based": False
        },
        "Philly Beef": {
            "case_quantity": 40,
            "is_weight_based": False
        },
        "40ct Baked Potatoes": {
            "case_quantity": 40,
            "is_weight_based": False
        },
        "Hot Dogs": {
            "case_quantity": 50,
            "is_weight_based": False
        },
    }

    for cat_name, cat_config in categories.items():
        db.add_category(
            cat_name,
            cat_config['case_quantity'],
            cat_config.get('is_weight_based', False),
            cat_config.get('oz_per_piece')
        )

    logger.info(f"Initialized {len(categories)} product categories")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    # Test initialization
    db = ProductMixDB()
    db.init_db()
    init_default_categories(db)

    print("Database initialized successfully!")
    print(f"Database path: {db.db_path}")
