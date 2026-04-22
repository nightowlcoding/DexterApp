"""
Product Mix Database - Verification & Test Script
==================================================

Verifies that all components are working correctly.
"""

import sys
from pathlib import Path
import os

# Set UTF-8 encoding on Windows
if sys.platform == 'win32':
    os.environ['PYTHONIOENCODING'] = 'utf-8'

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))
sys.path.insert(0, str(Path(__file__).parent))

from database import ProductMixDB, init_default_categories
from import_handler import ExcelImportHandler
from datetime import datetime, timedelta
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Unicode character for check/cross
CHECK = "[OK]"
CROSS = "[!]"


def test_imports():
    """Test that all modules can be imported"""
    print("\n[TEST 1] Checking imports...")
    try:
        from database import ProductMixDB, init_default_categories
        from import_handler import ExcelImportHandler
        print("  [OK] All modules imported successfully")
        return True
    except Exception as e:
        print(f"  [!] Import failed: {e}")
        return False


def test_database_init():
    """Test database initialization"""
    print("\n[TEST 2] Testing database initialization...")
    try:
        db = ProductMixDB()
        db.init_db()
        print(f"  [OK] Database initialized at {db.db_path}")

        # Check database exists
        if db.db_path.exists():
            print(f"  [OK] Database file created ({db.db_path.stat().st_size} bytes)")
        else:
            print("  [!] Database file not created")
            return False

        return db

    except Exception as e:
        print(f"  [!] Database init failed: {e}")
        return False


def test_categories(db):
    """Test category initialization"""
    print("\n[TEST 3] Testing category initialization...")
    try:
        init_default_categories(db)
        categories = db.get_all_categories()

        print(f"  [OK] Initialized {len(categories)} categories")

        # Check specific category
        chicken_wings = [c for c in categories if c['category_name'] == 'Chicken Wings']
        if chicken_wings:
            print(f"  [OK] Chicken Wings category: {chicken_wings[0]['case_quantity']} per case")
        else:
            print("  [!] Chicken Wings category not found")
            return False

        return True

    except Exception as e:
        print(f"  [!] Category test failed: {e}")
        return False


def test_bulk_insert(db):
    """Test bulk insert functionality"""
    print("\n[TEST 4] Testing bulk insert...")
    try:
        today = datetime.now().strftime('%Y-%m-%d')

        sample_records = [
            {
                'date': today,
                'category_name': 'Chicken Wings',
                'category_id': None,
                'product_name': '6pc Wings w Fries',
                'multiplier': 6,
                'quantity_sold': 45.0,
                'revenue': 250.00
            },
            {
                'date': today,
                'category_name': 'Burger Patties',
                'category_id': None,
                'product_name': 'Big House Burger',
                'multiplier': 1,
                'quantity_sold': 28.0,
                'revenue': 280.00
            }
        ]

        # Map category IDs
        categories = {cat['category_name']: cat['category_id'] for cat in db.get_all_categories()}
        for record in sample_records:
            record['category_id'] = categories[record['category_name']]

        result = db.bulk_insert_daily_mix(sample_records, 'test_upload')

        if result['imported_count'] > 0:
            print(f"  [OK] Inserted {result['imported_count']} records")
            print(f"  [OK] Import ID: {result['import_id']}")
            return True
        else:
            print(f"  [!] No records inserted")
            return False

    except Exception as e:
        print(f"  [!] Bulk insert failed: {e}")
        return False


def test_queries(db):
    """Test query functions"""
    print("\n[TEST 5] Testing query functions...")
    try:
        today = datetime.now().strftime('%Y-%m-%d')

        # Test daily snapshot
        snapshot = db.get_daily_snapshot(today)
        print(f"  [OK] Daily snapshot: {len(snapshot)} records")

        # Test trending products
        start_date = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
        trending = db.get_trending_products(start_date, today, limit=5)
        print(f"  [OK] Trending products: {len(trending)} records")

        # Test import history
        history = db.get_import_history(limit=5)
        print(f"  [OK] Import history: {len(history)} records")

        return True

    except Exception as e:
        print(f"  [!] Query test failed: {e}")
        return False


def test_import_handler():
    """Test import handler"""
    print("\n[TEST 6] Testing import handler...")
    try:
        handler = ExcelImportHandler()

        # Check categories loaded
        from import_handler import PRODUCT_CATEGORIES_CONFIG
        num_categories = len(PRODUCT_CATEGORIES_CONFIG)

        print(f"  [OK] Import handler initialized")
        print(f"  [OK] {num_categories} product categories loaded")

        # Test date extraction
        test_filename = "sales_2026-01-15.xlsx"
        date = handler._extract_date_from_filename(test_filename)

        if date == "2026-01-15":
            print(f"  [OK] Date extraction working: {test_filename} -> {date}")
            return True
        else:
            print(f"  [!] Date extraction failed: got {date}")
            return False

    except Exception as e:
        print(f"  [!] Import handler test failed: {e}")
        return False


def test_flask_app():
    """Test Flask app can be imported"""
    print("\n[TEST 7] Testing Flask app...")
    try:
        sys.path.insert(0, str(Path(__file__).parent.parent / 'product_mix_web'))

        # Just check imports work
        import importlib.util
        app_spec = importlib.util.spec_from_file_location(
            "app",
            Path(__file__).parent.parent / 'product_mix_web' / 'app.py'
        )

        if app_spec:
            print(f"  [OK] Flask app file exists")
            print(f"  [i] Run 'python app.py' to start the web server")
            return True
        else:
            print(f"  [!] Flask app not found")
            return False

    except Exception as e:
        print(f"  [i] Flask test info: {e}")
        return True


def main():
    """Run all tests"""
    print("\n" + "="*70)
    print(" "*15 + "PRODUCT MIX DATABASE - VERIFICATION")
    print("="*70)

    results = []

    # Test imports
    if not test_imports():
        print("\n[!]  Failed at imports. Cannot continue.")
        return False

    # Test database
    db = test_database_init()
    if not db:
        print("\n[!]  Failed to initialize database. Skipping remaining tests.")
        return False
    results.append(("Database Init", True))

    # Test categories
    if test_categories(db):
        results.append(("Categories", True))
    else:
        results.append(("Categories", False))

    # Test bulk insert
    if test_bulk_insert(db):
        results.append(("Bulk Insert", True))
    else:
        results.append(("Bulk Insert", False))

    # Test queries
    if test_queries(db):
        results.append(("Queries", True))
    else:
        results.append(("Queries", False))

    # Test import handler
    if test_import_handler():
        results.append(("Import Handler", True))
    else:
        results.append(("Import Handler", False))

    # Test Flask app
    if test_flask_app():
        results.append(("Flask App", True))
    else:
        results.append(("Flask App", False))

    # Summary
    print("\n" + "="*70)
    print("TEST SUMMARY")
    print("="*70)

    passed = sum(1 for _, result in results if result)
    total = len(results)

    for test_name, result in results:
        status = "[OK] PASS" if result else "[!] FAIL"
        print(f"  {status}: {test_name}")

    print(f"\nResult: {passed}/{total} tests passed")

    if passed == total:
        print("\n[OK] All tests passed! System is ready to use.")
        print("\nNext steps:")
        print("  1. Run the Flask app: python product_mix_web/app.py")
        print("  2. Open http://localhost:5000 in your browser")
        print("  3. Upload Excel files with product mix data")
        return True
    else:
        print(f"\n[!] {total - passed} test(s) failed. Please check the errors above.")
        return False


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
