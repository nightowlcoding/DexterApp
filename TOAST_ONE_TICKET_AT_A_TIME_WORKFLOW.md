# Toast One-Ticket Workflow (No API, No Export)

If Toast does not let you export the data you need, use this workflow:

1. Capture visible open checks from the list page.
2. Open tickets and capture full order details.
3. Export a combined CSV.
4. Run local theft-risk scan.

## 1) Install userscript extension (free)

- Chrome/Edge: install `Tampermonkey` extension.

## 2) Add capture script

- Create a new userscript in Tampermonkey.
- Paste contents of `toast_ticket_capture_userscript.js`.
- Save and enable it.

## 3) Capture checks before opening

- On the check search/list page, click `Save Visible Open Checks`.
- This captures all visible rows like `#36 (Open)` with date/time and amount.
- Move to next page and click again.

## 4) Capture opened ticket details

- Go to Toast admin ticket/check pages.
- You will see a floating panel: `Toast Ticket Capture`.
- For each ticket you open, click `Save This Ticket`.
- This captures fields from the modal (when visible):
	- `Order # / Check #`
	- `Created by` or `Server`
	- `Time Opened`
	- `TOTAL`, `Discounts`, `Tip`, `Balance Due`
	- inferred `status` such as `Paid`/`Open`

## 5) Export data at end

- Click `Export CSV` from the panel.
- Save file as `toast_ticket_capture.csv` (or any name).

## 6) Run local theft scan

```powershell
python .\toast_theft_scanner.py "C:\path\to\toast_ticket_capture.csv"
```

Outputs:

- `results\toast_theft_scan\suspicious_transactions.csv`
- `results\toast_theft_scan\employee_risk_summary.csv`

## Important notes

- This is risk detection, not proof.
- Review flagged checks with shift notes, manager approvals, and camera logs.
- Parsing depends on what text is visible on each ticket page; if a field is missing on screen, it cannot be captured.