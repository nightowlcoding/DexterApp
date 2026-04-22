# Product Mix Database System

A complete database solution for tracking restaurant product mix movements and changes on a daily basis. Upload multiple product mix files in bulk, track individual product performance, and analyze trends over time.

## Features

✅ **Daily Product Tracking**
- Track each product's quantity sold, revenue, and cost
- Automatic daily snapshots by date
- Multi-location support

✅ **Bulk Import**
- Upload up to 30 Excel files at once
- Automatic date extraction from filenames
- Validation and error reporting
- Transaction-based processing

✅ **Analytics & Trends**
- Track top performing products by revenue
- View 7/14/30/60/90 day trends
- Category-level summaries
- Sales history and changes

✅ **Web Dashboard**
- Clean, modern interface
- Real-time import status
- Interactive charts (Chart.js)
- Mobile-responsive design

✅ **Data Management**
- SQLite database with WAL mode for fast concurrent access
- Automatic backups via transactions
- Indexes optimized for common queries
- 12 pre-configured product categories

## Quick Start

### 1. Installation

```bash
# Install required dependencies
pip install flask pandas openpyxl

# Navigate to the product_mix_web directory
cd "Restaurant Management/product_mix_web"
```

### 2. Initialize Database

```bash
# Run from Restaurant Management/product_mix_db/
python -c "from database import ProductMixDB, init_default_categories; db = ProductMixDB(); db.init_db(); init_default_categories(db); print('Database initialized!')"
```

Or, run the quick start demo:

```bash
# From Restaurant Management/product_mix_db/
python QUICKSTART.py
```

### 3. Run the Web Application

```bash
# From Restaurant Management/product_mix_web/
python app.py
```

Visit `http://localhost:5000` in your browser.

## System Structure

```
Restaurant Management/
├── product_mix_db/
│   ├── __init__.py                 # Package initialization
│   ├── database.py                 # Core database operations
│   ├── models.py                   # API data models
│   ├── import_handler.py           # Excel/file parsing
│   ├── QUICKSTART.py               # Demo and test file
│   └── product_mix.db              # SQLite database (created on init)
│
└── product_mix_web/
    ├── __init__.py
    ├── app.py                      # Flask application
    ├── uploads/                    # Uploaded files storage
    ├── static/
    │   └── css/
    │       └── style.css
    └── templates/
        ├── base.html               # Base template
        ├── dashboard.html          # Main dashboard
        ├── upload.html             # Bulk upload interface
        ├── trends.html             # Analytics/trends page
        ├── product_detail.html     # Individual product view
        └── error.html              # Error page
```

## Database Schema

### Tables

**product_categories**
- category_id (PK)
- category_name (unique)
- case_quantity
- is_weight_based
- oz_per_piece (for weight calculations)

**products**
- product_id (PK)
- product_name
- category_id (FK)
- multiplier
- is_active

**daily_product_mix** (Main tracking table)
- mix_id (PK)
- date (indexed)
- product_id (FK)
- category_id (FK)
- quantity_sold
- revenue (optional)
- cost (optional)
- unit_price (optional)
- location_id (optional)

**import_runs** (Track uploads)
- import_id (PK)
- import_date
- filename
- num_records_imported
- num_errors
- error_details (JSON)

**product_trends** (Aggregated data)
- trend_id (PK)
- product_id (FK)
- date
- total_quantity
- total_revenue
- avg_unit_price

## API Endpoints

### Upload Endpoints

**POST /api/product-mix/bulk-upload**
- Upload multiple Excel files (max 30)
- Returns: import_id, imported_count, error_count

**GET /api/product-mix/upload-status/<import_id>**
- Check status of specific import
- Returns: import details and error list

**GET /api/product-mix/import-history**
- Recent import runs
- Query params: limit (default 50)

### Query Endpoints

**GET /api/product-mix/products**
- List all products
- Query params: category_id, active_only

**GET /api/product-mix/daily/<date>**
- Get all products for a specific date
- Format: YYYY-MM-DD

**GET /api/product-mix/product/<product_id>/history**
- Product history for date range
- Query params: days (default 30), location_id

**GET /api/product-mix/category/<category_id>/trends**
- Category analytics
- Query params: days (default 30)

### Analytics Endpoints

**GET /api/product-mix/trending**
- Top products by revenue
- Query params: days, limit, location_id

## Excel File Format

**Expected Structure:**
- Column H (8): Item Name/Product Name
- Column N (14): Qty Sold/Quantity

**Filename Requirements:**
- Include date in format: `YYYY-MM-DD`
- Examples:
  - `sales_2026-01-15.xlsx`
  - `product_mix_2026-01-15.xlsx`
  - `daily_2026_01_15.csv`

## Web Application Pages

### Dashboard (/)
- Overview statistics
- Recent imports list
- Top performing products
- Quick action buttons

### Upload Page (/upload)
- Drag-drop or file browser
- Support for multiple files (up to 30)
- Optional location assignment
- Real-time progress tracking
- Recent uploads sidebar

### Trends Page (/trends)
- Time period filter (7/14/30/60/90 days)
- Top products filter
- Location filter
- Interactive charts (revenue, volume, pie)
- Detailed trends table

### Product Detail (/product/<id>)
- Product statistics (total qty, revenue, avg)
- Sales history chart (quantity and revenue)
- Daily breakdown table

## Using the System

### Step 1: Prepare Excel Files

Your Excel files should follow this structure:
```
Sales Report - 2026-01-15.xlsx

Column H: Item Name               Column N: Qty Sold
─────────────────────────────────├──────────────────
6pc Wings w Fries                 │ 45
10pc Wings w Fries                │ 32
Big House Burger                  │ 28
...
```

Make sure the **filename includes the date** (YYYY-MM-DD format).

### Step 2: Upload Files

1. Navigate to `/upload`
2. Select up to 30 Excel files
3. Optionally assign a location
4. Click "Upload Files"
5. Monitor progress
6. View import details

### Step 3: View Data

- **Dashboard**: See recent activity and top products
- **Analytics**: Filter by time period and analyze trends
- **Product Details**: Click any product to see history

### Step 4: Schedule Bulk Imports

To automate daily imports, you can:

```python
from pathlib import Path
from product_mix_db import ProductMixDB, ExcelImportHandler

# Setup
db = ProductMixDB()
handler = ExcelImportHandler()

# Import files from directory
files = list(Path('uploads').glob('*.xlsx'))
records, errors = handler.parse_multiple_files([str(f) for f in files])

# Map categories and insert
categories = {cat['category_name']: cat['category_id'] for cat in db.get_all_categories()}
for record in records:
    record['category_id'] = categories[record['category_name']]

result = db.bulk_insert_daily_mix(records, 'daily_batch_import')
print(f"Imported: {result['imported_count']}, Errors: {result['error_count']}")
```

## Pre-Configured Categories

The system comes with 12 pre-configured product categories from your existing productmixextraction.py:

1. **Chicken Wings** (250 per case)
2. **Beef Cutlets** (28 per case)
3. **Chicken Boneless** (40 lbs per case, weight-based)
4. **Chicken Breast 6oz** (53 per case)
5. **Burger Patties** (40 lbs per case, weight-based)
6. **Ribeye Roll** (70 lbs per case, weight-based)
7. **Shrimp 41-50 (Small)** (460 per case)
8. **Shrimp 16-20 (Large)** (180 per case)
9. **Catfish** (48 per case)
10. **Philly Beef** (40 per case)
11. **40ct Baked Potatoes** (40 per case)
12. **Hot Dogs** (50 per case)

Each category includes all associated menu items with multipliers (same as productmixextraction.py).

## Troubleshooting

### Database won't initialize
```bash
# Ensure directory exists
mkdir -p "Restaurant Management/product_mix_db"

# Delete and recreate database
rm "Restaurant Management/product_mix_db/product_mix.db"
python -c "from product_mix_db import ProductMixDB, init_default_categories; db = ProductMixDB(); db.init_db(); init_default_categories(db)"
```

### Files not importing
- Check filename includes date (YYYY-MM-DD)
- Verify Excel columns: H (item name), N (quantity)
- Check for empty cells or invalid data

### Charts not displaying
- Use modern browsers (Chrome, Firefox, Safari, Edge)
- Check browser console for JavaScript errors
- Ensure JavaScript is enabled

### Flask app won't start
```bash
# Install missing dependencies
pip install flask pandas openpyxl

# Run with verbose output
python app.py --debug

# Check if port 5000 is in use
# Modify app.run() to use different port if needed
```

## Performance Tips

1. **Batch Imports**: Upload multiple files at once for better performance (transactions)
2. **Date Filtering**: Use date filters to reduce query results
3. **Database Maintenance**: Periodically check import_run table size
4. **Location Filtering**: Tag records with location for faster multi-location queries

## Future Enhancements

- PDF/image receipt scanning
- Machine learning trend prediction
- Automatic alerts for low inventory/trends
- Export reports to CSV/PDF
- Integration with POS systems
- Real-time sync across locations
- Mobile app

## Support & Issues

For issues or feature requests, check the following:
- Review logs in Flask app output
- Check database file permissions
- Verify Python version (3.8+)
- Ensure all dependencies are installed

## License

This system is part of the AIO-Python project.
