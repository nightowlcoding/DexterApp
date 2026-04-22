# BillAverage Weekly Run (No Troubleshooting)

## Fastest way (recommended)
- Double-click `run_billaverage.bat`

## PowerShell way
```powershell
.\run_billaverage.ps1
```

## What the launcher does automatically
1. Uses `venv\Scripts\python.exe`
2. Creates venv if missing
3. Checks required packages (`streamlit`, `pandas`, `openpyxl`, `pyarrow`)
4. Installs requirements only if needed
5. Starts the app with `streamlit run`

## Important
Do **not** run this app with plain `python Tools\billaverage_streamlit.py`.
If you do, it now auto-launches Streamlit for you.
