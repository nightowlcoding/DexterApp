"""
Database module for RestaurantStack-Combined app.
Handles SQLite connection, schema initialization, and multi-tenant data structure.
"""

import sqlite3
import os
import uuid
import logging
from pathlib import Path
from contextlib import contextmanager
from typing import Optional, Dict, Any, List, Tuple

logger = logging.getLogger(__name__)


class Database:
    """SQLite database manager with multi-tenant support."""
    
    def __init__(self, db_path: str = None):
        """
        Initialize database connection.
        
        Args:
            db_path: Path to SQLite database file. 
                    Defaults to ~/Documents/RestaurantStack-Combined/app.db
        """
        if db_path is None:
            db_dir = Path.home() / "Documents" / "RestaurantStack-Combined"
            db_dir.mkdir(parents=True, exist_ok=True)
            db_path = str(db_dir / "app.db")
        
        self.db_path = db_path
        self.connection_pool = []
        self._init_db()
    
    def _init_db(self):
        """Initialize database connection and create schema if needed."""
        try:
            conn = sqlite3.connect(self.db_path)
            conn.execute("PRAGMA journal_mode=WAL")  # Write-Ahead Logging for concurrency
            conn.execute("PRAGMA timeout=30000")  # 30 second timeout
            conn.execute("PRAGMA foreign_keys=ON")  # Enable foreign key constraints
            
            # Create schema
            self._create_schema(conn)
            conn.commit()
            conn.close()
            
            logger.info(f"Database initialized: {self.db_path}")
        except Exception as e:
            logger.error(f"Failed to initialize database: {e}")
            raise
    
    def _create_schema(self, conn: sqlite3.Connection):
        """Create all tables if they don't exist."""
        cursor = conn.cursor()

        def ensure_columns(table_name: str, column_definitions: List[Tuple[str, str]]):
            existing_columns = {
                row[1] for row in cursor.execute(f"PRAGMA table_info({table_name})").fetchall()
            }
            for column_name, column_type in column_definitions:
                if column_name not in existing_columns:
                    cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_type}")
        
        # ============= USER & AUTH TABLES (Manager App) =============
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                full_name TEXT,
                phone TEXT,
                is_system_admin BOOLEAN DEFAULT 0,
                is_active BOOLEAN DEFAULT 1,
                failed_login_attempts INTEGER DEFAULT 0,
                account_locked_until TIMESTAMP,
                accepted_terms_date TIMESTAMP,
                email_verification_token TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # ============= COMPANY & MULTI-TENANT TABLES =============
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS companies (
                id TEXT PRIMARY KEY,
                name TEXT UNIQUE NOT NULL,
                logo_path TEXT,
                address TEXT,
                phone TEXT,
                email TEXT,
                website TEXT,
                tax_id TEXT,
                settings TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS locations (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                name TEXT NOT NULL,
                address TEXT,
                phone TEXT,
                manager_user_id TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (manager_user_id) REFERENCES users(id),
                UNIQUE(company_id, name)
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS user_companies (
                user_id TEXT NOT NULL,
                company_id TEXT NOT NULL,
                role TEXT DEFAULT 'staff',
                permissions TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (user_id, company_id),
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (company_id) REFERENCES companies(id)
            )
        """)
        
        # ============= SESSIONS & SECURITY TABLES =============
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS sessions (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                company_id TEXT NOT NULL,
                token TEXT UNIQUE NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_activity TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                expires_at TIMESTAMP,
                ip_address TEXT,
                user_agent TEXT,
                is_active BOOLEAN DEFAULT 1,
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (company_id) REFERENCES companies(id)
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                user_id TEXT,
                action TEXT NOT NULL,
                details TEXT,
                ip_address TEXT,
                timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (user_id) REFERENCES users(id)
            )
        """)

        ensure_columns(
            "users",
            [
                ("full_name", "TEXT"),
                ("phone", "TEXT"),
                ("is_system_admin", "BOOLEAN DEFAULT 0"),
            ],
        )

        ensure_columns(
            "companies",
            [
                ("website", "TEXT"),
            ],
        )
        
        # ============= INVENTORY TABLES (from Inventory Control 3) =============
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS products (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                name TEXT NOT NULL,
                product_number TEXT,
                brand TEXT,
                package_size TEXT,
                group_name TEXT,
                case_count_type TEXT,
                sort_order INTEGER,
                category TEXT,
                unit_cost REAL,
                unit_price REAL,
                quantity_in_stock REAL DEFAULT 0,
                reorder_level REAL,
                supplier TEXT,
                notes TEXT,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                UNIQUE(company_id, name)
            )
        """)

        ensure_columns(
            "products",
            [
                ("product_number", "TEXT"),
                ("brand", "TEXT"),
                ("package_size", "TEXT"),
                ("group_name", "TEXT"),
                ("case_count_type", "TEXT"),
                ("sort_order", "INTEGER"),
            ],
        )

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS inventory_snapshots (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                location_id TEXT,
                snapshot_date DATE NOT NULL,
                product_number TEXT NOT NULL,
                quantity REAL NOT NULL,
                source TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (location_id) REFERENCES locations(id),
                UNIQUE(company_id, location_id, snapshot_date, product_number)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS order_snapshots (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                location_id TEXT,
                order_date DATE NOT NULL,
                product_number TEXT NOT NULL,
                quantity REAL NOT NULL,
                source TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (location_id) REFERENCES locations(id),
                UNIQUE(company_id, location_id, order_date, product_number)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS invoice_imports (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                location_id TEXT,
                import_id TEXT,
                filename TEXT,
                delivery_date DATE,
                imported_at TIMESTAMP,
                matched_count INTEGER,
                new_products_created INTEGER,
                total_products INTEGER,
                metadata TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (location_id) REFERENCES locations(id),
                UNIQUE(company_id, import_id)
            )
        """)

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS import_runs (
                id TEXT PRIMARY KEY,
                source_name TEXT NOT NULL,
                started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP,
                stats_json TEXT,
                notes TEXT
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                location_id TEXT,
                product_id TEXT NOT NULL,
                quantity REAL NOT NULL,
                unit_cost REAL,
                last_counted TIMESTAMP,
                last_updated TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                notes TEXT,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (location_id) REFERENCES locations(id),
                FOREIGN KEY (product_id) REFERENCES products(id),
                UNIQUE(company_id, location_id, product_id)
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                location_id TEXT,
                order_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                order_items TEXT,
                total_price REAL,
                status TEXT DEFAULT 'pending',
                vendor TEXT,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (location_id) REFERENCES locations(id)
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS order_invoices (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                order_id TEXT,
                invoice_number TEXT UNIQUE,
                pdf_path TEXT,
                created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                total_amount REAL,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (order_id) REFERENCES orders(id)
            )
        """)
        
        # ============= OPERATIONS TABLES (Daily Log, Cash, Employees) =============
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS employees (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                location_id TEXT,
                first_name TEXT NOT NULL,
                last_name TEXT NOT NULL,
                email TEXT,
                phone TEXT,
                position TEXT,
                certifications TEXT,
                hire_date TIMESTAMP,
                is_active BOOLEAN DEFAULT 1,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (location_id) REFERENCES locations(id)
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS daily_logs (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                location_id TEXT,
                employee_id TEXT,
                log_date DATE NOT NULL,
                shift TEXT,
                sales_by_category TEXT,
                total_sales REAL,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (location_id) REFERENCES locations(id),
                FOREIGN KEY (employee_id) REFERENCES employees(id)
            )
        """)
        
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS cash_entries (
                id TEXT PRIMARY KEY,
                company_id TEXT NOT NULL,
                location_id TEXT,
                entry_date DATE NOT NULL,
                shift TEXT,
                coins TEXT,
                bills TEXT,
                credit_cards TEXT,
                total_cash REAL,
                notes TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (company_id) REFERENCES companies(id),
                FOREIGN KEY (location_id) REFERENCES locations(id)
            )
        """)
        
        # Create indexes for performance
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_companies_name ON companies(name)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_user_companies_company ON user_companies(company_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_products_company ON products(company_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_products_company_product_number ON products(company_id, product_number)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_inventory_company ON inventory(company_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_inventory_snapshots_company_date ON inventory_snapshots(company_id, snapshot_date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_order_snapshots_company_date ON order_snapshots(company_id, order_date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_orders_company ON orders(company_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_daily_logs_date ON daily_logs(log_date)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_employees_company ON employees(company_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_audit_company ON audit_log(company_id)")
    
    @contextmanager
    def get_connection(self, timeout: int = 30):
        """
        Get a database connection from the pool.
        
        Args:
            timeout: Connection timeout in seconds
            
        Yields:
            sqlite3.Connection
        """
        conn = None
        try:
            conn = sqlite3.connect(self.db_path, timeout=timeout)
            conn.row_factory = sqlite3.Row  # Return rows as dict-like objects
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            yield conn
            conn.commit()
        except Exception as e:
            if conn:
                conn.rollback()
            logger.error(f"Database connection error: {e}")
            raise
        finally:
            if conn:
                conn.close()
    
    def execute(self, query: str, params: tuple = (), fetch: bool = False) -> Any:
        """
        Execute a SQL query.
        
        Args:
            query: SQL query string
            params: Query parameters
            fetch: If True, fetch one row; if 'all', fetch all rows; if False, return rowcount
            
        Returns:
            Query result depending on fetch parameter
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            
            if fetch == 'all':
                return cursor.fetchall()
            elif fetch is True:
                return cursor.fetchone()
            else:
                return cursor.rowcount
    
    def execute_many(self, query: str, params: List[tuple]) -> int:
        """
        Execute multiple SQL queries.
        
        Args:
            query: SQL query string
            params: List of parameter tuples
            
        Returns:
            Number of rows affected
        """
        with self.get_connection() as conn:
            cursor = conn.cursor()
            cursor.executemany(query, params)
            return cursor.rowcount
    
    def close(self):
        """Close all connections."""
        for conn in self.connection_pool:
            conn.close()
        self.connection_pool.clear()


# Global database instance
_db_instance = None


def init_db(db_path: str = None) -> Database:
    """Initialize the global database instance."""
    global _db_instance
    _db_instance = Database(db_path)
    return _db_instance


def get_db() -> Database:
    """Get the global database instance."""
    global _db_instance
    if _db_instance is None:
        _db_instance = Database()
    return _db_instance
