# Transfer & Backup Guide

## Complete Folder Contents

This folder contains everything needed to run Inventory Control 3:

```text
Inventory Control 3/
├── app.py
├── README.md
├── QUICK_START.md
├── TRANSFER_GUIDE.md
├── PRE_RELEASE_CHECKLIST.md
├── requirements.txt
├── start.sh
├── start.bat
├── run_smoke_test.bat
├── run_preflight.bat
├── run_preflight.sh
├── test_app.py
├── Update - Sept 13th.csv
├── data/
├── backups/
└── exports/
```

## How to Transfer

### Method 1: Copy the entire folder

Copy the entire `Inventory Control 3` folder to:
- another location on your computer
- external storage
- cloud storage
- another computer
- a network drive

### Method 2: Compress it first

Mac/Linux:

```bash
tar -czf "Inventory_Control_3_Backup.tar.gz" "Inventory Control 3"
```

Windows:
- right-click the folder
- choose compress to ZIP

### Method 3: Use git

```bash
cd "Inventory Control 3"
git init
git add .
git commit -m "Initial Inventory Control 3 backup"
```

## How to Run After Transfer

### Mac/Linux

```bash
cd "/path/to/Inventory Control 3"
./start.sh
```

Or:

```bash
python3 app.py
```

### Windows

Double-click `start.bat`

This uses the splash-screen launcher, waits for the app to be ready, and opens the browser automatically.

Or:

```cmd
cd "C:\path\to\Inventory Control 3"
start.bat
```

Or run the Flask server directly without the splash screen:

```cmd
cd "C:\path\to\Inventory Control 3"
python app.py
```

## What Gets Saved

Important working files:
- `Update - Sept 13th.csv`
- `data/inventory_database.json`
- `data/orders_database.json`
- `data/invoice_import_log.json`
- `data/order_price_log.json` when present
- everything in `backups/`
- everything in `exports/`

## Backup Recommendations

### Automatic

The app already creates backups when:
- products are changed
- invoices create new products
- CSV-backed product data is saved

### Manual

Recommended before major edits or moving machines:
1. close the app
2. copy the whole folder
3. optionally run `run_preflight.bat` or `run_preflight.sh` before packing it up

## Sharing With Team Members

### Shared folder
- one shared copy
- everyone runs the same folder
- everyone sees the same data

### Separate copies
- each user gets a copy
- export/import data manually when needed

### Centralized host
- run the app on one machine
- others connect to it on the network
- default local port is `5003`

## Troubleshooting After Transfer

### Missing dependencies

```bash
pip install -r requirements.txt
```

### Permission denied on Mac/Linux

```bash
chmod +x start.sh run_preflight.sh
```

### Port 5003 already in use

Edit the `app.run(...)` port in `app.py`.

### Missing product CSV

Make sure `Update - Sept 13th.csv` is in the same folder as `app.py`.

## Recommended Verification After Transfer

1. run `start.bat` on Windows or `start.sh` on Mac/Linux
2. confirm it opens on `http://localhost:5003`
3. run the smoke test with `python test_app.py` or `run_smoke_test.bat`
4. if this is a release candidate, run `run_preflight.bat` or `run_preflight.sh`

## Transfer Checklist

- [ ] Copy the whole `Inventory Control 3` folder
- [ ] Confirm `Update - Sept 13th.csv` is included
- [ ] Confirm `data/`, `backups/`, and `exports/` are included
- [ ] Install dependencies on the new machine if needed
- [ ] Start the app successfully
- [ ] Verify products load
- [ ] Verify saved data is present
- [ ] Run the smoke test

## Support

If something fails after transfer:
1. check Python is installed
2. install `requirements.txt`
3. verify folder permissions
4. run the smoke test to narrow the problem
5. Ensure CSV file has correct name and format

---

**Remember:** This folder is completely self-contained and portable. Everything needed to run the system is included!
