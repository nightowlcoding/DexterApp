"""
Product Mix Database - Quick Start Guide
=========================================

This file demonstrates how to use the Product Mix Database system.
"""

import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent))

from product_mix_db import (
    ProductMixDB,
    ExcelImportHandler,
    init_default_categories
)
from datetime import datetime, timedelta
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def demo_database_setup():
    """Demonstrate database initialization"""
    print("\n" + "="*60)
    print("DEMO: Database Setup")
    print("="*60)

    # Initialize database
    db = ProductMixDB()
    db.init_db()
    init_default_categories(db)

    print("✓ Database initialized successfully")
    print(f"  Location: {db.db_path}")

    # Show categories
    categories = db.get_all_categories()
    print(f"\n✓ Loaded {len(categories)} product categories:")
    for cat in categories[:5]:
        print(f"  - {cat['category_name']} ({cat['case_quantity']} per case)")
    if len(categories) > 5:
        print(f"  ... and {len(categories) - 5} more")

    return db


def demo_sample_data(db: ProductMixDB):
    """Demonstrate bulk insert with sample data"""
    print("\n" + "="*60)
    print("DEMO: Bulk Insert Sample Data")
    print("="*60)

    # Create sample records
    today = datetime.now().strftime('%Y-%m-%d')
    yesterday = (datetime.now() - timedelta(days=1)).strftime('%Y-%m-%d')

    sample_records = [
        {
            'date': today,
            'category_name': 'Chicken Wings',
            'category_id': None,  # Will be populated
            'product_name': '6pc Wings w Fries',
            'multiplier': 6,
            'quantity_sold': 45.0,
            'revenue': 250.00,
            'cost': 85.00,
        },
        {
            'date': today,
            'category_name': 'Chicken Wings',
            'category_id': None,
            'product_name': '10pc Wings w Fries',
            'multiplier': 10,
            'quantity_sold': 32.0,
            'revenue': 320.00,
            'cost': 110.00,
        },
        {
            'date': today,
            'category_name': 'Burger Patties',
            'category_id': None,
            'product_name': 'Big House Burger',
            'multiplier': 1,
            'quantity_sold': 28.0,
            'revenue': 280.00,
            'cost': 95.00,
        },
        {
            'date': yesterday,
            'category_name': 'Chicken Wings',
            'category_id': None,
            'product_name': '6pc Wings w Fries',
            'multiplier': 6,
            'quantity_sold': 52.0,
            'revenue': 260.00,
            'cost': 90.00,
        },
    ]

    # Map category names to IDs
    categories = {cat['category_name']: cat['category_id'] for cat in db.get_all_categories()}
    for record in sample_records:
        record['category_id'] = categories[record['category_name']]

    # Bulk insert
    result = db.bulk_insert_daily_mix(sample_records, 'demo_upload_' + datetime.now().strftime('%Y%m%d_%H%M%S'))

    print(f"✓ Imported {result['imported_count']} records")
    print(f"  Import ID: {result['import_id']}")
    print(f"  Errors: {result['error_count']}")


def demo_queries(db: ProductMixDB):
    """Demonstrate database queries"""
    print("\n" + "="*60)
    print("DEMO: Query Data")
    print("="*60)

    today = datetime.now().strftime('%Y-%m-%d')

    # Get daily snapshot
    snapshot = db.get_daily_snapshot(today)
    print(f"\n✓ Daily Snapshot for {today}:")
    print(f"  Total products: {len(snapshot)}")
    for product in snapshot[:3]:
        print(f"  - {product['product_name']}: {product['quantity_sold']} units (${product['revenue'] or 0:.2f})")

    # Get product movement
    if snapshot:
        product_id = snapshot[0].get('mix_id')
        start_date = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
        end_date = today

        history = db.get_product_movement(1, start_date, end_date)
        print(f"\n✓ Product History (7 days):")
        print(f"  Records found: {len(history)}")

    # Get trending products
    start_date = (datetime.now() - timedelta(days=7)).strftime('%Y-%m-%d')
    trending = db.get_trending_products(start_date, today, limit=5)
    print(f"\n✓ Trending Products (Last 7 days):")
    for product in trending:
        print(f"  - {product['product_name']}: ${product['total_revenue'] or 0:.2f} revenue")

    # Get import history
    imports = db.get_import_history(limit=5)
    print(f"\n✓ Recent Imports:")
    for imp in imports[:3]:
        print(f"  - {imp['filename']}: {imp['num_records_imported']} records on {imp['import_date']}")


def demo_web_app():
    """Instructions for running the web app"""
    print("\n" + "="*60)
    print("DEMO: Running the Web Application")
    print("="*60)

    print("""
✓ To start the web application:

  1. Install requirements:
     pip install flask pandas openpyxl

  2. Run the Flask app:
     python app.py

  3. Open your browser:
     http://localhost:5000

✓ Features available:

  Dashboard:
    - View recent imports
    - See top performing products
    - Quick statistics

  Upload:
    - Bulk upload up to 30 Excel files
    - Track import progress
    - View import history

  Analytics:
    - View trending products
    - Filter by time period and location
    - Interactive charts and tables

  Product Details:
    - View individual product history
    - See sales trends
    - Export daily data
    """)


def main():
    """Run all demos"""
    print("\n" + "="*70)
    print(" "*15 + "PRODUCT MIX DATABASE - QUICK START GUIDE")
    print("="*70)

    # Initialize database
    db = demo_database_setup()

    # Insert sample data
    demo_sample_data(db)

    # Run queries
    demo_queries(db)

    # Web app instructions
    demo_web_app()

    print("\n" + "="*70)
    print(" "*20 + "Demo completed successfully!")
    print("="*70 + "\n")


if __name__ == "__main__":
    main()
