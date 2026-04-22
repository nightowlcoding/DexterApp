# Pre-Release Checklist

Use this before shipping changes to Inventory Control 3.

## Fast Path

Windows:

```text
run_preflight.bat
```

Mac/Linux:

```bash
./run_preflight.sh
```

## Manual Checklist

1. Confirm the product CSV is present as `Update - Sept 13th.csv`.
2. Run a syntax check for the main app and smoke test.
3. Run the workflow smoke test.
4. Start the app and confirm it opens on `http://localhost:5003`.
5. Verify the `Manage Products` view still shows the `Review Unassigned Product Mix Items` panel.
6. Upload a real or sample invoice if the release touched invoice parsing.
7. Confirm new invoice-created items still land in `Unassigned`.
8. Confirm an item can still be classified as `Assigned Sub` and linked to a parent.
9. Check that no temporary test product or invoice residue remains.
10. If documentation changed, verify `README.md` and `QUICK_START.md` still match the current port and startup flow.

## Expected Automated Checks

The preflight runner currently does this:
- `py_compile` on `app.py` and `test_app.py`
- self-cleaning smoke test for the `Unassigned -> Assigned Sub` workflow

If either step fails, stop there and fix it before release.