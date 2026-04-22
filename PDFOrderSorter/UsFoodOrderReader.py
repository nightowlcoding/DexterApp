import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd


REQUIRED_COLUMNS = {"ProductNumber", "ProductDescription", "QtyShip"}
GENERATED_OUTPUT_PREFIX = "grouped_invoice_summary"


def get_app_icon_path():
    return Path(__file__).resolve().with_name("us_foods_icon.ico")


def get_settings_path():
    return Path(__file__).resolve().with_name("invoice_folder_reader_settings.json")


def load_settings():
    settings_path = get_settings_path()
    if not settings_path.exists():
        return {}

    try:
        return json.loads(settings_path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_settings(settings):
    settings_path = get_settings_path()
    settings_path.write_text(json.dumps(settings, indent=2), encoding="utf-8")


def get_last_folder():
    settings = load_settings()
    last_folder = settings.get("last_folder", "")
    if not last_folder:
        return ""

    folder = Path(last_folder).expanduser()
    return str(folder) if folder.exists() and folder.is_dir() else ""


def set_last_folder(folder_path):
    settings = load_settings()
    settings["last_folder"] = str(Path(folder_path).expanduser().resolve())
    save_settings(settings)


def open_path(path):
    resolved = Path(path).expanduser().resolve()
    if not resolved.exists():
        raise FileNotFoundError(f"Path not found: {resolved}")

    if os.name == "nt":
        os.startfile(resolved)  # type: ignore[attr-defined]
        return

    subprocess.Popen(["xdg-open", str(resolved)])


def apply_window_icon(window):
    icon_path = get_app_icon_path()
    if not icon_path.exists():
        return

    try:
        window.iconbitmap(icon_path)
    except Exception:
        pass


def normalize_product_number(value):
    if pd.isna(value):
        return ""

    text = str(value).strip()
    if text.endswith(".0"):
        number_part = text[:-2]
        if number_part.isdigit():
            return number_part
    return text


def find_csv_files(folder_path, exclude_paths=None):
    folder = Path(folder_path).expanduser().resolve()
    if not folder.exists():
        raise FileNotFoundError(f"Folder not found: {folder}")
    if not folder.is_dir():
        raise NotADirectoryError(f"Path is not a folder: {folder}")

    excluded = {Path(path).expanduser().resolve() for path in (exclude_paths or [])}
    csv_files = sorted(
        path
        for path in folder.iterdir()
        if path.is_file()
        and path.suffix.lower() == ".csv"
        and path.resolve() not in excluded
        and not path.stem.startswith(GENERATED_OUTPUT_PREFIX)
    )
    if not csv_files:
        raise FileNotFoundError(f"No CSV files found in folder: {folder}")
    return folder, csv_files


def load_invoice_data(csv_files):
    dataframes = []
    for csv_file in csv_files:
        try:
            df = pd.read_csv(csv_file)
        except Exception as exc:
            raise ValueError(f"Failed to read CSV file: {csv_file}") from exc

        missing_columns = REQUIRED_COLUMNS.difference(df.columns)
        if missing_columns:
            missing_list = ", ".join(sorted(missing_columns))
            raise ValueError(f"Missing required columns in {csv_file.name}: {missing_list}")

        df = df.copy()
        df = df.dropna(how="all")
        if df.empty:
            continue

        df["ProductNumber"] = df["ProductNumber"].apply(normalize_product_number)
        df["ProductDescription"] = df["ProductDescription"].fillna("").astype(str).str.strip()
        df["SourceFile"] = csv_file.name
        dataframes.append(df)

    if not dataframes:
        raise ValueError("CSV files were found, but all invoice rows were empty")

    return pd.concat(dataframes, ignore_index=True)


def aggregate_invoices(combined_df, quantity_file=None):
    aggregation = {"QtyShip": "sum", "SourceFile": "nunique"}
    if "ExtendedPrice" in combined_df.columns:
        aggregation["ExtendedPrice"] = "sum"

    grouped_df = combined_df.groupby(["ProductNumber", "ProductDescription"], as_index=False).agg(aggregation)
    grouped_df = grouped_df.rename(columns={"SourceFile": "InvoiceFileCount"})
    grouped_df = grouped_df.sort_values(by=["ProductNumber", "ProductDescription"], kind="stable")

    if not quantity_file:
        return grouped_df

    quantity_path = Path(quantity_file).expanduser().resolve()
    if not quantity_path.exists():
        raise FileNotFoundError(f"Quantity file not found: {quantity_path}")

    try:
        quantity_df = pd.read_csv(quantity_path)
    except Exception as exc:
        raise ValueError(f"Failed to read quantity file: {quantity_path}") from exc

    required_quantity_columns = {"ProductNumber", "Quantity"}
    missing_columns = required_quantity_columns.difference(quantity_df.columns)
    if missing_columns:
        missing_list = ", ".join(sorted(missing_columns))
        raise ValueError(f"Missing required columns in quantity file: {missing_list}")

    quantity_df = quantity_df.copy()
    quantity_df["ProductNumber"] = quantity_df["ProductNumber"].apply(normalize_product_number)
    merged_df = pd.merge(
        grouped_df,
        quantity_df[["ProductNumber", "Quantity"]],
        on="ProductNumber",
        how="left",
    )
    merged_df["Units"] = merged_df["QtyShip"] * merged_df["Quantity"]
    return merged_df


def build_default_output_path(folder):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return folder / f"grouped_invoice_summary_{timestamp}.csv"


def pick_folder_with_splash():
    try:
        import tkinter as tk
        from tkinter import filedialog
    except Exception as exc:
        raise RuntimeError("Tkinter is required for the folder picker workflow") from exc

    root = tk.Tk()
    root.overrideredirect(True)
    root.configure(bg="#10233f")
    apply_window_icon(root)

    width = 460
    height = 240
    screen_width = root.winfo_screenwidth()
    screen_height = root.winfo_screenheight()
    pos_x = (screen_width - width) // 2
    pos_y = (screen_height - height) // 2
    root.geometry(f"{width}x{height}+{pos_x}+{pos_y}")

    tk.Label(
        root,
        text="Invoice Folder Reader",
        font=("Segoe UI", 20, "bold"),
        bg="#10233f",
        fg="white",
    ).pack(pady=(50, 10))
    tk.Label(
        root,
        text="Preparing folder scan and grouped CSV export",
        font=("Segoe UI", 11),
        bg="#10233f",
        fg="#c8d7eb",
    ).pack()
    tk.Label(
        root,
        text="Select your invoice folder when the picker opens",
        font=("Segoe UI", 10),
        bg="#10233f",
        fg="#8fb3d9",
    ).pack(pady=(8, 0))

    root.update_idletasks()
    root.after(1200, root.quit)
    root.mainloop()

    root.withdraw()
    initial_dir = get_last_folder() or str(Path.home())
    selected_folder = filedialog.askdirectory(
        title="Select Folder With Invoice CSV Files",
        initialdir=initial_dir,
        parent=root,
    )
    root.destroy()
    return selected_folder.strip()


def show_result_window(summary):
    try:
        import tkinter as tk
        from tkinter import messagebox
    except Exception:
        return

    window = tk.Tk()
    window.title("Invoice Folder Reader")
    window.configure(bg="#f5f7fb")
    window.resizable(False, False)
    apply_window_icon(window)

    width = 560
    screen_width = window.winfo_screenwidth()
    screen_height = window.winfo_screenheight()
    pos_x = (screen_width - width) // 2
    window.geometry(f"{width}x100+{pos_x}+40")

    header = tk.Frame(window, bg="#10233f", padx=24, pady=18)
    header.pack(fill="x")
    tk.Label(
        header,
        text="US Foods Invoice Summary",
        font=("Segoe UI", 18, "bold"),
        bg="#10233f",
        fg="white",
    ).pack(anchor="w")
    tk.Label(
        header,
        text="Folder scan completed successfully",
        font=("Segoe UI", 10),
        bg="#10233f",
        fg="#c8d7eb",
    ).pack(anchor="w", pady=(4, 0))

    body = tk.Frame(window, bg="#f5f7fb", padx=24, pady=20)
    body.pack(fill="both", expand=True)

    rows = [
        ("Invoice folder", str(summary["folder"])),
        ("CSV files scanned", str(summary["csv_count"])),
        ("Grouped product rows", str(summary["grouped_count"])),
        ("Total QtyShip", f"{summary['total_qty_ship']:g}"),
        ("Saved output", str(summary["output_file"])),
    ]

    for label_text, value_text in rows:
        tk.Label(
            body,
            text=label_text,
            font=("Segoe UI", 10, "bold"),
            bg="#f5f7fb",
            fg="#22324a",
            anchor="w",
        ).pack(fill="x")
        tk.Label(
            body,
            text=value_text,
            font=("Segoe UI", 10),
            bg="#ffffff",
            fg="#243b53",
            anchor="w",
            justify="left",
            wraplength=500,
            padx=10,
            pady=8,
            relief="solid",
            bd=1,
        ).pack(fill="x", pady=(4, 12))

    button_row = tk.Frame(body, bg="#f5f7fb")
    button_row.pack(fill="x", pady=(8, 0))

    def handle_open_export():
        try:
            open_path(summary["output_file"])
        except Exception as exc:
            messagebox.showerror("Open Export Failed", str(exc), parent=window)

    tk.Button(
        button_row,
        text="Open Exported CSV",
        command=handle_open_export,
        font=("Segoe UI", 10, "bold"),
        bg="#e8eef7",
        fg="#10233f",
        relief="flat",
        padx=18,
        pady=8,
        activebackground="#d9e5f3",
        activeforeground="#10233f",
    ).pack(side="left")

    tk.Button(
        button_row,
        text="Close",
        command=window.destroy,
        font=("Segoe UI", 10, "bold"),
        bg="#10233f",
        fg="white",
        relief="flat",
        padx=18,
        pady=8,
        activebackground="#1d4f8c",
        activeforeground="white",
    ).pack(side="right")

    window.update_idletasks()
    required_width = max(width, window.winfo_reqwidth())
    required_height = window.winfo_reqheight()
    final_width = min(required_width, max(320, screen_width - 80))
    final_height = min(required_height, max(240, screen_height - 80))
    pos_x = max((screen_width - final_width) // 2, 20)
    pos_y = max((screen_height - final_height) // 2, 20)
    window.geometry(f"{final_width}x{final_height}+{pos_x}+{pos_y}")

    window.mainloop()


def process_folder(folder_path, output_path=None, quantity_file=None):
    folder = Path(folder_path).expanduser().resolve()
    output_file = Path(output_path).expanduser().resolve() if output_path else build_default_output_path(folder)
    folder, csv_files = find_csv_files(folder, exclude_paths=[output_file])
    combined_df = load_invoice_data(csv_files)
    grouped_df = aggregate_invoices(combined_df, quantity_file=quantity_file)

    grouped_df.to_csv(output_file, index=False)

    total_qty_ship = float(grouped_df["QtyShip"].sum()) if "QtyShip" in grouped_df.columns else 0.0
    print(f"Scanned {len(csv_files)} CSV files from: {folder}")
    print(f"Grouped into {len(grouped_df)} product rows")
    print(f"Total QtyShip: {total_qty_ship:g}")
    print(f"Saved output to: {output_file}")
    return {
        "folder": folder,
        "output_file": output_file,
        "csv_count": len(csv_files),
        "grouped_count": len(grouped_df),
        "total_qty_ship": total_qty_ship,
    }


def parse_args():
    parser = argparse.ArgumentParser(
        description="Scan a folder of invoice CSV files, group products, and export totals."
    )
    parser.add_argument("folder", nargs="?", help="Folder containing invoice CSV files")
    parser.add_argument(
        "--output",
        help="Optional output CSV path. Defaults to a timestamped grouped_invoice_summary file inside the invoice folder.",
    )
    parser.add_argument(
        "--quantity-file",
        help="Optional quantity lookup CSV with ProductNumber and Quantity columns.",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    folder = args.folder
    interactive_launch = not bool(folder)
    if not folder:
        folder = pick_folder_with_splash()
        if not folder:
            print("No folder selected. Exiting.")
            return 0

    set_last_folder(folder)
    summary = process_folder(folder, output_path=args.output, quantity_file=args.quantity_file)
    if interactive_launch:
        show_result_window(summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())