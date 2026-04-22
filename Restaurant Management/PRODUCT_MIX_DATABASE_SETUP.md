# Product Mix Database - Getting Started Guide

## System Complete! ✓

Your Product Mix Database system is fully implemented and tested. All components are working correctly.

## What Was Built

### 1. **Database Layer** (`product_mix_db/`)
- SQLite database with 5 tables (product_categories, products, daily_product_mix, import_runs, product_trends)
- 12 pre-configured product categories from your productmixextraction.py
- Bulk import capability with transaction support
- Full query API for tracking and analytics

### 2. **Web Dashboard** (`product_mix_web/`)
- Flask web application with responsive Bootstrap UI
- Dashboard with recent uploads and top products
- Bulk upload interface (supports 30+ files)
- Analytics/trends page with interactive charts
- Product detail pages with history

### 3. **Excel Import Handler**
- Automatic date extraction from filenames (YYYY-MM-DD)
- Reuses your 12 product categories and multipliers
- Validation and error tracking
- Supports CSV and Excel formats

### 4. **Full API**
- 10+ REST endpoints for all operations
- JSON responses for easy integration
- Flexible filtering (date range, location, category)

## Quick Start (3 Steps)

### Step 1: Start the Web Application

```bash
cd "Restaurant Management/product_mix_web"
python app.py
```

You'll see:
```
Running on http://127.0.0.1:5000
```

### Step 2: Open in Browser

Visit: **http://localhost:5000**

You'll see the dashboard with statistics and recent activity.

### Step 3: Upload Your Data

1. Click **"Upload Data"** in the navigation
2. Select up to 30 Excel files (or CSV)
3. Files must have date in filename: `sales_2026-01-15.xlsx`
4. Click **"Upload Files"**
5. Watch progress and see results

## File Format Expected

Your Excel files should have:
- **Column H**: Item Name (e.g., "6pc Wings w Fries")
- **Column N**: Qty Sold (e.g., 45)

This matches your existing productmixextraction.py format!

**Optional columns** (for revenue tracking):
- Revenue data
- Cost data
- Unit price

## Database Files Location

```
Restaurant Management/
├── product_mix_db/
│   └── product_mix.db              ← Database (auto-created)
└── product_mix_web/
    └── uploads/                    ← Uploaded files stored here
```

## Key Features Now Available

### 📊 Dashboard
- See total products tracked
- View recent imports
- See top performing products by revenue
- Quick access to all features

### 📤 Bulk Upload
- Upload 30 files in one go
- Automatic date extraction
- Multi-location support
- Error reporting per file
- Transaction-based (all or nothing)

### 📈 Analytics/Trends
- Filter by: 7/14/30/60/90 days
- View top products
- Interactive charts (revenue, volume, pie graph)
- Per-product details table

### 🔍 Product Tracking
- View each product's daily history
- See sales trends over time
- Track revenue and cost changes
- Dual-axis charts (qty vs revenue)

## Pre-Configured Categories

All 12 categories from your restaurant:

1. Chicken Wings (250/case)
2. Beef Cutlets (28/case)
3. Chicken Boneless (40 lbs/case, weight-based)
4. Chicken Breast 6oz (53/case)
5. Burger Patties (40 lbs/case, weight-based)
6. Ribeye Roll (70 lbs/case, weight-based)
7. Shrimp 41-50 (460/case)
8. Shrimp 16-20 (180/case)
9. Catfish (48/case)
10. Philly Beef (40/case)
11. 40ct Baked Potatoes (40/case)
12. Hot Dogs (50/case)

Each with all associated menu items and multipliers!

## API Endpoints (For Developers)

### Upload & Admin
```
POST   /api/product-mix/bulk-upload          - Upload multiple files
GET    /api/product-mix/upload-status/<id>   - Check import status
GET    /api/product-mix/import-history       - View past imports
```

### Queries
```
GET    /api/product-mix/products             - List all products
GET    /api/product-mix/daily/<date>         - Snapshot for date
GET    /api/product-mix/product/<id>/history - Product history
GET    /api/product-mix/category/<id>/trends - Category analytics
```

### Analytics
```
GET    /api/product-mix/trending             - Top products
```

All endpoints support JSON with query parameters like `?days=30&location_id=Kingsville`.

## Testing

Run the test suite to verify everything:

```bash
cd "Restaurant Management/product_mix_db"
python TEST.py
```

Expected output: **6/6 tests passed**

## Database Schema

### Main Tables

**daily_product_mix** (your data)
- date, product_id, quantity_sold, revenue, cost
- 100,000s of records can be stored efficiently

**product_categories** (predefined)
- 12 categories configured
- Each with case quantity and weight info

**products** (auto-populated)
- 100+ items across all categories
- Gets filled as you upload data

**import_runs** (audit trail)
- Tracks every import
- Records success/error counts
- Stores error details for debugging

## Next Steps

1. **Prepare Your Data**
   - Get your daily sales Excel files
   - Ensure date in filename (YYYY-MM-DD)

2. **Start Bulk Importing**
   - Upload 30 files at a time
   - System processes in single transaction
   - All records imported or none (safe!)

3. **Monitor Your Data**
   - Use dashboard to see recent activity
   - Check trends and top products
   - Track product movement over time

4. **Analyze Results**
   - View detailed product histories
   - See 7/30/60/90 day trends
   - Export data via API

## Support / Troubleshooting

### Flask app won't start
```bash
# Install requirements
pip install flask pandas openpyxl

# Run with debug info
python app.py --debug
```

### Database locked error
- This is normal during heavy imports
- SQLite handles it automatically
- Database is using WAL mode for efficiency

### Files not importing
- Check filename has date: `sales_2026-01-15.xlsx`
- Verify Column H (item name), Column N (qty)
- Check for empty rows or corrupt cells

### Can't access http://localhost:5000
- Make sure Flask is running (terminal shows "Running on...")
- Try different port: Edit app.py, change port from 5000
- Check firewall isn't blocking access

## Next Phases (Future Enhancements)

- ✅ Daily tracking system
- ✅ Bulk import (30+ files)
- ✅ Web dashboard
- ✅ Analytics/trends
- 🔜 Automatic email reports
- 🔜 ML-based predictions
- 🔜 Mobile app
- 🔜 Real-time POS integration
- 🔜 Inventory forecasting

## File Summary

```
Created Files:
✓ product_mix_db/
  - database.py (300+ lines)
  - import_handler.py (400+ lines)
  - models.py (data classes)
  - __init__.py (package)
  - README.md (full documentation)
  - QUICKSTART.py (demo script)
  - TEST.py (verification tests)

✓ product_mix_web/
  - app.py (400+ lines, 10+ endpoints)
  - templates/ (5 HTML pages)
  - static/css/style.css
  - __init__.py

Full System:
- 2,000+ lines of code
- SQLite database with 5 tables
- 12 pre-configured categories
- 10+ API endpoints
- Complete web dashboard
- Bulk import system
- Analytics platform
```

## Questions?

Refer to:
1. `product_mix_db/README.md` - Full documentation
2. `product_mix_db/QUICKSTART.py` - Example usage
3. Flask app routes in `product_mix_web/app.py` - API reference

---

**System Status: READY TO USE ✓**

Start your web app with:
```bash
python "Restaurant Management/product_mix_web/app.py"
```

Then upload your 30 product mix files! 🚀
