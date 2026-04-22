# Inventory Control 3

A web-based multi-location inventory management system for tracking products, inventories, invoice imports, and product-mix review workflows.

## Folder Structure

```text
Inventory Control 3/
├── app.py
├── README.md
├── QUICK_START.md
├── requirements.txt
├── start.bat
├── start.sh
├── run_smoke_test.bat
├── test_app.py
├── Update - Sept 13th.csv
├── data/
├── backups/
└── exports/
```

## Quick Start

### 1. Install dependencies

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

On Windows, you can also double-click `start.bat` to use the shared workspace `venv`, install dependencies, and launch the app.

`start.bat` now routes through the splash-screen launcher, uses the same icon shown by the desktop shortcut, and opens the browser automatically when the app is ready.

To create a one-click desktop icon that shows a splash screen and opens the browser automatically, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\create_inventory_control_3_shortcut.ps1
```

### 2. Confirm your product CSV exists

Keep your master product file in this folder as:

```text
Update - Sept 13th.csv
```

Expected columns:
- Product Number
- Product Description
- Product Brand
- Product Package Size

The app will add and preserve:
- Group Name
- Case Count Type
- Sub Parent Product Number

### 3. Run the app

Recommended Windows startup:

```text
start.bat
```

This uses the splash-screen launcher and opens the browser when startup completes.

```bash
python app.py
```

Running `python app.py` starts the Flask server directly without the splash screen.

Or use the desktop shortcut named `Inventory Control 3` after running the shortcut creator once.

### 4. Open the app

- Local: http://localhost:5003
- Network: http://YOUR_IP:5003

## Main Features

### Inventory Entry
- Select location
- Choose inventory date
- Enter quantities
- Save and reload counts
- Search and sort products

### Saved Inventories
- Import inventory from CSV
- View all saved inventory dates
- Export to CSV
- Delete old records
- Reopen saved counts for editing

### Orders and Invoice Imports
- Upload order CSVs
- Upload invoice CSVs
- Capture latest observed product pricing
- Add missing invoice products into the product list automatically

### Manage Products
- Add, edit, and delete products
- Upload a refreshed product CSV
- Review newly created `Unassigned` products
- Reclassify an item into a normal category
- Mark an item as `Assigned Sub`
- Link each assigned sub to one parent product-mix item

### Product-Mix Review Workflow

When invoice uploads create products that are not already in the master list, the app adds them at the bottom of the product list with `Group Name = Unassigned`.

Use `Manage Products` to:
- review all `Unassigned` items in one place
- decide whether each item is a normal categorized product or a sub
- assign a sub to exactly one parent product-mix item

`Assigned Sub` items stay grouped at the bottom of product-mix displays.

## Data Storage

The app stores its working data inside this folder:

- `data/inventory_database.json`
- `data/orders_database.json`
- `data/invoice_import_log.json`
- `data/order_price_log.json` when price observations exist
- `backups/` for generated CSV and product backups
- `exports/` for generated output files

## Importing Inventory from CSV

You can import inventory counts from a CSV instead of entering them manually.

Required columns:
- `Product Number` or equivalent
- `Quantity` or equivalent

Example:

```csv
Product Number,Quantity
12345,10
67890,25
11111,5
```

How to import:
1. Open `Saved Inventories`
2. Select the location
3. Choose the inventory date
4. Select the CSV file
5. Review the import result message

## Smoke Test

Run the repeatable workflow smoke test to verify the `Unassigned -> Assigned Sub` path without leaving behind product, order, log, or backup changes:

```bash
python test_app.py
```

On Windows, you can also double-click:

```text
run_smoke_test.bat
```

The smoke test:
- uploads a one-line invoice
- confirms the new item appears in `Unassigned`
- reclassifies it as `Assigned Sub`
- confirms it leaves the `Unassigned` queue
- restores touched files afterward

## Notes

- Product list changes create backups automatically
- Inventory and order data are saved immediately
- Port 5003 is used by default

## Troubleshooting

**Can't access the application:**
- Ensure port 5003 is not already in use
- If you're on Windows, prefer `start.bat` or the desktop shortcut so the launcher can wait for readiness before opening the browser
- Check firewall settings if testing from another device

**Products not loading:**
- Verify the file name is `Update - Sept 13th.csv`
- Check the CSV includes the required columns
- Confirm the file is in the same folder as `app.py`

**Want to verify the new product-review flow:**
- Run `python test_app.py` or `run_smoke_test.bat`

---

Version: 3.0
Last Updated: April 2026
