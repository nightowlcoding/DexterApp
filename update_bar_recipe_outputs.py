from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.worksheet.pagebreak import Break

DEFAULT_INPUT_PATH = Path(r"C:\Users\arnol\OneDrive\Documents\Excel\Bar Binder Gemini.xlsx")
DEFAULT_OUTPUT_DIR = Path("results") / "bar_recipe_outputs"
SOURCE_SHEET_NAME = "Data Sheet"
THIN_SIDE = Side(style="thin")
THICK_SIDE = Side(style="medium")


def normalize_text(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def looks_like_quantity(value: str) -> bool:
    if not value:
        return False
    lowered = value.lower()
    quantity_tokens = (
        "oz",
        "top off",
        "fill",
        "splash",
        "dash",
        "part",
        "parts",
        "shot",
        "shots",
        "ml",
        "cl",
        "tbsp",
        "tsp",
    )
    has_digit = any(char.isdigit() for char in lowered)
    return has_digit or any(token in lowered for token in quantity_tokens)


def extract_records(input_path: Path) -> list[dict[str, str | int]]:
    workbook = load_workbook(input_path, read_only=True, data_only=True)
    if SOURCE_SHEET_NAME not in workbook.sheetnames:
        raise ValueError(
            f"Sheet '{SOURCE_SHEET_NAME}' not found. Available sheets: {workbook.sheetnames}"
        )

    sheet = workbook[SOURCE_SHEET_NAME]

    records: list[dict[str, str | int]] = []
    for row_index, row in enumerate(
        sheet.iter_rows(min_row=2, max_col=17, values_only=True), start=2
    ):
        recipe_name = normalize_text(row[0])
        if not recipe_name:
            continue

        instructions = normalize_text(row[15] if len(row) > 15 else "")
        recipe_type = normalize_text(row[16] if len(row) > 16 else "")

        for slot in range(1, 8):
            ingredient_col = 1 + (slot - 1) * 2
            quantity_col = ingredient_col + 1
            ingredient = normalize_text(row[ingredient_col] if len(row) > ingredient_col else "")
            quantity = normalize_text(row[quantity_col] if len(row) > quantity_col else "")

            if not ingredient and not quantity:
                continue

            quality_flag = ""
            if ingredient and not quantity:
                quality_flag = "missing_quantity"
            elif quantity and not ingredient:
                quality_flag = "missing_ingredient"
            elif ingredient and quantity and not looks_like_quantity(quantity):
                quality_flag = "quantity_maybe_shifted"

            records.append(
                {
                    "recipe_name": recipe_name,
                    "ingredient_slot": slot,
                    "ingredient": ingredient,
                    "quantity": quantity,
                    "additional_instructions": instructions,
                    "additional_type": recipe_type,
                    "quality_flag": quality_flag,
                    "source_row": row_index,
                }
            )

    return records


def build_summary(records: Iterable[dict[str, str | int]]) -> list[dict[str, str | int]]:
    aggregate: dict[str, dict[str, object]] = defaultdict(
        lambda: {
            "occurrences": 0,
            "recipes": set(),
            "quantity_examples": set(),
            "quality_flags": set(),
        }
    )

    for record in records:
        ingredient = str(record["ingredient"]).strip()
        if not ingredient:
            continue

        entry = aggregate[ingredient]
        entry["occurrences"] = int(entry["occurrences"]) + 1
        entry["recipes"].add(str(record["recipe_name"]))

        quantity = str(record["quantity"]).strip()
        if quantity:
            entry["quantity_examples"].add(quantity)

        quality_flag = str(record["quality_flag"]).strip()
        if quality_flag:
            entry["quality_flags"].add(quality_flag)

    summary_rows: list[dict[str, str | int]] = []
    for ingredient, entry in sorted(aggregate.items(), key=lambda item: item[0].lower()):
        quantity_examples = sorted(entry["quantity_examples"])
        quality_flags = sorted(entry["quality_flags"])

        summary_rows.append(
            {
                "ingredient": ingredient,
                "occurrences": int(entry["occurrences"]),
                "recipe_count": len(entry["recipes"]),
                "quantity_examples": " | ".join(quantity_examples[:5]),
                "quality_flags": " | ".join(quality_flags),
            }
        )

    summary_rows.sort(
        key=lambda row: (-int(row["recipe_count"]), -int(row["occurrences"]), str(row["ingredient"]).lower())
    )
    return summary_rows


def write_csv(path: Path, rows: list[dict[str, str | int]]) -> None:
    if not rows:
        path.write_text("", encoding="utf-8")
        return

    fieldnames = list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def write_excel(path: Path, rows: list[dict[str, str | int]], summary_rows: list[dict[str, str | int]]) -> None:
    workbook = Workbook()

    detail_sheet = workbook.active
    detail_sheet.title = "RecipeIngredients"
    write_sheet(detail_sheet, rows)
    format_detail_sheet(detail_sheet)

    summary_sheet = workbook.create_sheet("IngredientSummary")
    write_sheet(summary_sheet, summary_rows)

    metadata_sheet = workbook.create_sheet("RunInfo")
    metadata_rows = [
        {"key": "generated_at", "value": datetime.now().isoformat(timespec="seconds")},
        {"key": "source_sheet", "value": SOURCE_SHEET_NAME},
        {"key": "record_count", "value": len(rows)},
        {"key": "ingredient_count", "value": len(summary_rows)},
    ]
    write_sheet(metadata_sheet, metadata_rows)

    workbook.save(path)


def write_sheet(sheet, rows: list[dict[str, str | int]]) -> None:
    if not rows:
        return

    headers = list(rows[0].keys())
    sheet.append(headers)
    for row in rows:
        sheet.append([row.get(header, "") for header in headers])


def format_detail_sheet(sheet) -> None:
    if sheet.max_row < 2:
        return

    header_map = {
        str(sheet.cell(row=1, column=column_index).value).strip(): column_index
        for column_index in range(1, sheet.max_column + 1)
        if sheet.cell(row=1, column=column_index).value is not None
    }

    recipe_column = header_map.get("recipe_name")
    ingredient_slot_column = header_map.get("ingredient_slot")
    ingredient_column = header_map.get("ingredient")
    quantity_column = header_map.get("quantity")
    instructions_column = header_map.get("additional_instructions")
    type_column = header_map.get("additional_type")

    for column_index in range(6, sheet.max_column + 1):
        column_letter = sheet.cell(row=1, column=column_index).column_letter
        sheet.column_dimensions[column_letter].hidden = True

    if ingredient_slot_column is not None:
        sheet.column_dimensions[sheet.cell(row=1, column=ingredient_slot_column).column_letter].hidden = True

    recipe_groups: list[tuple[int, int]] = []
    instruction_groups: list[tuple[int, int]] = []

    if recipe_column is not None:
        recipe_groups = merge_and_style_consecutive_values(sheet, recipe_column)

    if instructions_column is not None:
        instruction_groups = merge_and_style_by_groups(
            sheet,
            instructions_column,
            recipe_groups,
        )

    if type_column is not None:
        merge_and_style_consecutive_values(sheet, type_column)

    if ingredient_column is not None:
        apply_center_alignment_to_column(sheet, ingredient_column)

    if quantity_column is not None:
        apply_center_alignment_to_column(sheet, quantity_column)

    apply_thin_borders_to_text_cells(sheet)

    if recipe_column is not None and quantity_column is not None:
        apply_thick_group_outline_range(sheet, recipe_column, quantity_column, recipe_groups)
    elif recipe_column is not None:
        apply_thick_group_borders(sheet, recipe_column, recipe_groups)

    if instructions_column is not None:
        apply_thick_group_borders(sheet, instructions_column, recipe_groups)
        apply_thick_group_borders(sheet, instructions_column, instruction_groups)

    autosize_visible_columns(sheet)
    apply_print_formatting(sheet, recipe_groups)


def merge_and_style_consecutive_values(sheet, column_index: int) -> list[tuple[int, int]]:
    start_row = 2
    end_row = sheet.max_row

    if end_row < start_row:
        return []

    run_start = start_row
    run_value = normalize_text(sheet.cell(row=start_row, column=column_index).value)
    groups: list[tuple[int, int]] = []

    for row_index in range(start_row + 1, end_row + 1):
        current_value = normalize_text(sheet.cell(row=row_index, column=column_index).value)
        if current_value == run_value:
            continue

        if style_group_cell(sheet, column_index, run_start, row_index - 1, run_value):
            groups.append((run_start, row_index - 1))
        run_start = row_index
        run_value = current_value

    if style_group_cell(sheet, column_index, run_start, end_row, run_value):
        groups.append((run_start, end_row))

    return groups


def merge_and_style_by_groups(
    sheet,
    column_index: int,
    groups: list[tuple[int, int]],
) -> list[tuple[int, int]]:
    styled_groups: list[tuple[int, int]] = []
    for start_row, end_row in groups:
        value = normalize_text(sheet.cell(row=start_row, column=column_index).value)
        if style_group_cell(sheet, column_index, start_row, end_row, value):
            styled_groups.append((start_row, end_row))
    return styled_groups


def style_group_cell(sheet, column_index: int, start_row: int, end_row: int, value: str) -> bool:
    if not value:
        return False

    if end_row > start_row:
        sheet.merge_cells(
            start_row=start_row,
            start_column=column_index,
            end_row=end_row,
            end_column=column_index,
        )

    anchor_cell = sheet.cell(row=start_row, column=column_index)
    anchor_cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    anchor_cell.font = Font(size=14)

    for row_index in range(start_row, end_row + 1):
        current_height = sheet.row_dimensions[row_index].height
        if current_height is None or current_height < 24:
            sheet.row_dimensions[row_index].height = 24

    return True


def apply_thin_borders_to_text_cells(sheet) -> None:
    border = Border(left=THIN_SIDE, right=THIN_SIDE, top=THIN_SIDE, bottom=THIN_SIDE)
    for row_index in range(1, sheet.max_row + 1):
        for column_index in range(1, sheet.max_column + 1):
            cell = sheet.cell(row=row_index, column=column_index)
            if normalize_text(cell.value):
                cell.border = border


def apply_thick_group_borders(
    sheet, column_index: int, groups: list[tuple[int, int]]
) -> None:
    for start_row, end_row in groups:
        for row_index in range(start_row, end_row + 1):
            cell = sheet.cell(row=row_index, column=column_index)
            top_side = THICK_SIDE if row_index == start_row else None
            bottom_side = THICK_SIDE if row_index == end_row else None
            set_border_sides(
                cell,
                left=THICK_SIDE,
                right=THICK_SIDE,
                top=top_side,
                bottom=bottom_side,
            )


def apply_thick_group_outline_range(
    sheet, start_column: int, end_column: int, groups: list[tuple[int, int]]
) -> None:
    for start_row, end_row in groups:
        for row_index in range(start_row, end_row + 1):
            for column_index in range(start_column, end_column + 1):
                cell = sheet.cell(row=row_index, column=column_index)
                left_side = THICK_SIDE if column_index == start_column else None
                right_side = THICK_SIDE if column_index == end_column else None
                top_side = THICK_SIDE if row_index == start_row else None
                bottom_side = THICK_SIDE if row_index == end_row else None
                set_border_sides(
                    cell,
                    left=left_side,
                    right=right_side,
                    top=top_side,
                    bottom=bottom_side,
                )


def apply_center_alignment_to_column(sheet, column_index: int) -> None:
    for row_index in range(2, sheet.max_row + 1):
        cell = sheet.cell(row=row_index, column=column_index)
        if not normalize_text(cell.value):
            continue
        existing = cell.alignment
        cell.alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=existing.wrap_text,
            text_rotation=existing.text_rotation,
            shrink_to_fit=existing.shrink_to_fit,
            indent=existing.indent,
            relativeIndent=existing.relativeIndent,
            justifyLastLine=existing.justifyLastLine,
            readingOrder=existing.readingOrder,
        )


def set_border_sides(cell, left=None, right=None, top=None, bottom=None) -> None:
    existing = cell.border
    cell.border = Border(
        left=left if left is not None else existing.left,
        right=right if right is not None else existing.right,
        top=top if top is not None else existing.top,
        bottom=bottom if bottom is not None else existing.bottom,
        diagonal=existing.diagonal,
        diagonalDown=existing.diagonalDown,
        diagonalUp=existing.diagonalUp,
        outline=existing.outline,
        vertical=existing.vertical,
        horizontal=existing.horizontal,
    )


def autosize_visible_columns(sheet) -> None:
    min_width = 10
    max_width = 60

    for column_index in range(1, sheet.max_column + 1):
        column_letter = sheet.cell(row=1, column=column_index).column_letter
        if sheet.column_dimensions[column_letter].hidden:
            continue

        max_length = 0
        for row_index in range(1, sheet.max_row + 1):
            cell_value = sheet.cell(row=row_index, column=column_index).value
            cell_text = normalize_text(cell_value)
            if not cell_text:
                continue
            max_length = max(max_length, len(cell_text))

        if max_length == 0:
            continue

        adjusted_width = min(max(min_width, max_length + 2), max_width)
        sheet.column_dimensions[column_letter].width = adjusted_width


def apply_print_formatting(sheet, recipe_groups: list[tuple[int, int]]) -> None:
    last_visible_column = find_last_visible_column(sheet)
    sheet.print_area = f"A1:{last_visible_column}{sheet.max_row}"
    sheet.print_title_rows = "1:1"

    sheet.page_setup.orientation = "portrait"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_LETTER
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = False
    sheet.sheet_properties.pageSetUpPr.fitToPage = True

    sheet.print_options.horizontalCentered = True
    sheet.page_margins.left = 0.25
    sheet.page_margins.right = 0.25
    sheet.page_margins.top = 0.35
    sheet.page_margins.bottom = 0.35
    sheet.page_margins.header = 0.2
    sheet.page_margins.footer = 0.2

    apply_recipe_aware_page_breaks(sheet, recipe_groups, max_rows_per_page=20)


def find_last_visible_column(sheet) -> str:
    for column_index in range(sheet.max_column, 0, -1):
        column_letter = sheet.cell(row=1, column=column_index).column_letter
        if not sheet.column_dimensions[column_letter].hidden:
            return column_letter
    return "A"


def apply_recipe_aware_page_breaks(
    sheet,
    recipe_groups: list[tuple[int, int]],
    max_rows_per_page: int,
) -> None:
    sheet.row_breaks = type(sheet.row_breaks)()

    used_rows_on_page = 0

    for start_row, end_row in recipe_groups:
        group_size = end_row - start_row + 1

        if group_size > max_rows_per_page:
            used_rows_on_page = group_size % max_rows_per_page
            continue

        if used_rows_on_page > 0 and used_rows_on_page + group_size > max_rows_per_page:
            sheet.row_breaks.append(Break(id=start_row - 1))
            used_rows_on_page = 0

        used_rows_on_page += group_size
        if used_rows_on_page == max_rows_per_page:
            used_rows_on_page = 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Update bar recipe output files from the source Excel workbook."
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=DEFAULT_INPUT_PATH,
        help=f"Path to source workbook (default: {DEFAULT_INPUT_PATH})",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Directory for generated output files (default: {DEFAULT_OUTPUT_DIR})",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    input_path: Path = args.input
    output_dir: Path = args.output_dir

    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    output_dir.mkdir(parents=True, exist_ok=True)

    records = extract_records(input_path)
    summary_rows = build_summary(records)

    details_csv = output_dir / "recipe_ingredients_long.csv"
    summary_csv = output_dir / "ingredient_usage_summary.csv"
    details_xlsx = output_dir / "bar_recipe_outputs.xlsx"

    write_csv(details_csv, records)
    write_csv(summary_csv, summary_rows)
    write_excel(details_xlsx, records, summary_rows)

    print("Updated output files:")
    print(f"- {details_csv.resolve()}")
    print(f"- {summary_csv.resolve()}")
    print(f"- {details_xlsx.resolve()}")
    print(f"Records: {len(records)} | Unique ingredients: {len(summary_rows)}")


if __name__ == "__main__":
    main()
