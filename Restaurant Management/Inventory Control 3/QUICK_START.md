# QUICK START GUIDE

## One-Minute Setup

### Mac/Linux Users

```bash
cd "Inventory Control 3"
./start.sh
```

### Windows Users

Double-click `start.bat`

`start.bat` now installs dependencies into the shared workspace environment, shows the splash screen, and opens the browser automatically.

If you want a desktop icon with a splash screen, run:

```powershell
powershell -ExecutionPolicy Bypass -File .\create_inventory_control_3_shortcut.ps1
```

Then use the `Inventory Control 3` shortcut on your desktop.

The desktop shortcut uses the same splash-screen launcher as `start.bat`.

### Or run Python directly

```bash
cd "Inventory Control 3"
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Then open: http://localhost:5003

---

## What’s In This Folder

- `app.py`
- `Update - Sept 13th.csv`
- `README.md`
- `TRANSFER_GUIDE.md`
- `start.bat` and `start.sh`
- `test_app.py`
- `run_smoke_test.bat`

---

## Main Things You Can Do

1. Inventory Entry
   Choose a location, pick a date, enter counts, and save.

2. Saved Inventories
   Review old counts, export them, or delete old records.

3. Manage Products
   Add products, edit categories, review `Unassigned` invoice-created items, and assign subs to a parent item.

4. Orders and Invoice Uploads
   Upload order and invoice CSVs and let the app create missing products automatically.

---

## Quick Troubleshooting

Problem: The app will not start
Solution: Run `start.bat` once so dependencies install into the shared workspace environment

Problem: Port is already in use
Solution: Edit `app.py` and change the configured port from 5003

Problem: Products are missing
Solution: Make sure `Update - Sept 13th.csv` is in this folder

Problem: You want to verify the new review workflow
Solution: Run `python test_app.py` or double-click `run_smoke_test.bat`

---

## More Help

- `README.md` for the full guide
- `TRANSFER_GUIDE.md` for backup and move instructions

---

Ready to start? Run `start.bat`, `start.sh`, or the desktop shortcut and wait for the browser to open http://localhost:5003
