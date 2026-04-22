# Toast Free Theft Scanner

Use this script to scan Toast CSV exports for suspicious activity without paying for the Toast API.

## Script

- `toast_theft_scanner.py`

## How to use

1. Export CSV reports from Toast admin (for example: check search, discounts, voids, refunds).
2. Save them in one folder.
3. Run:

```powershell
python .\toast_theft_scanner.py "C:\path\to\toast_exports"
```

Or run against one file:

```powershell
python .\toast_theft_scanner.py "C:\path\to\checksearch.csv"
```

## Output files

Created under `results\toast_theft_scan\` by default:

- `suspicious_transactions.csv`
- `employee_risk_summary.csv`

## Tuning sensitivity

You can adjust thresholds:

```powershell
python .\toast_theft_scanner.py "C:\path\to\toast_exports" --min-score 20 --void-abs 30 --refund-abs 40
```

## Notes

- This is a risk scanner, not proof of theft.
- Always verify flagged checks with manager logs, camera review, and shift notes.