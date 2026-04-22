from pathlib import Path
from openpyxl import load_workbook

file_path = Path(r"C:\Users\arnol\OneDrive\Desktop\Bar_Recipe_Manager_Final.xlsx")

print(f"Exists: {file_path.exists()}")
if not file_path.exists():
    raise SystemExit("File not found")

wb = load_workbook(file_path, read_only=True, data_only=True)
print("Sheets:", wb.sheetnames)

for sheet_name in wb.sheetnames:
    ws = wb[sheet_name]
    print(f"\n--- {sheet_name} ---")
    print(f"Rows: {ws.max_row}, Columns: {ws.max_column}")
    for i, row in enumerate(
        ws.iter_rows(
            min_row=1,
            max_row=min(5, ws.max_row),
            min_col=1,
            max_col=min(10, ws.max_column),
            values_only=True,
        ),
        start=1,
    ):
        print(f"R{i}: {row}")
