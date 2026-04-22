"""Business logic for inventory module."""

from io import BytesIO
from typing import Any, Dict, List, Optional

import pandas as pd

from core.database import get_db
from core.models import Product, Order


def _normalize_product_number(value: Any) -> str:
    """Normalize product numbers from CSV/Excel values to canonical string form."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = str(value).strip()
    if not text:
        return ""
    # Many spreadsheets parse numeric ids as floats like 12345.0; strip only trailing .0.
    if text.endswith(".0"):
        integer_part = text[:-2]
        if integer_part.isdigit():
            return integer_part
    return text


def _read_upload_dataframe(filename: str, file_bytes: bytes) -> pd.DataFrame:
    """Read uploaded CSV/XLSX while tolerating escaped newline payloads from some clients."""
    lower = (filename or "").lower()
    if lower.endswith(".xlsx") or lower.endswith(".xls"):
        return pd.read_excel(BytesIO(file_bytes))

    csv_bytes = file_bytes
    # Some clients submit CSV text with literal \n characters instead of real newlines.
    if b"\n" not in csv_bytes and b"\\n" in csv_bytes:
        try:
            csv_text = csv_bytes.decode("utf-8")
            csv_text = csv_text.replace("\\r\\n", "\n").replace("\\n", "\n")
            csv_bytes = csv_text.encode("utf-8")
        except Exception:
            pass
    return pd.read_csv(BytesIO(csv_bytes))


def list_products(company_id: str) -> List[Dict[str, Any]]:
    return Product.list_for_company(company_id)


def list_locations(company_id: str) -> List[Dict[str, Any]]:
    rows = get_db().execute(
        """SELECT id, name
           FROM locations
           WHERE company_id = ? AND is_active = 1
           ORDER BY name""",
        (company_id,),
        fetch="all",
    )
    return [dict(row) for row in rows] if rows else []


def list_snapshot_dates(company_id: str, location_id: Optional[str]) -> List[str]:
    if not location_id:
        return []
    rows = get_db().execute(
        """SELECT DISTINCT snapshot_date
           FROM inventory_snapshots
           WHERE company_id = ? AND location_id = ?
           ORDER BY snapshot_date DESC""",
        (company_id, location_id),
        fetch="all",
    )
    return [row["snapshot_date"] for row in rows] if rows else []


def get_inventory_snapshot(company_id: str, location_id: Optional[str], snapshot_date: Optional[str]) -> List[Dict[str, Any]]:
    if not location_id or not snapshot_date:
        return []
    rows = get_db().execute(
        """SELECT p.product_number, p.name, p.brand, p.package_size, p.group_name, s.quantity
           FROM inventory_snapshots s
           LEFT JOIN products p
             ON p.company_id = s.company_id AND p.product_number = s.product_number
           WHERE s.company_id = ? AND s.location_id = ? AND s.snapshot_date = ?
           ORDER BY COALESCE(p.group_name, 'ZZZ'), COALESCE(p.name, s.product_number)""",
        (company_id, location_id, snapshot_date),
        fetch="all",
    )
    return [dict(row) for row in rows] if rows else []


def list_inventory_snapshots(company_id: str, location_id: Optional[str] = None) -> List[Dict[str, Any]]:
    if location_id:
        rows = get_db().execute(
            """SELECT s.location_id, l.name AS location_name, s.snapshot_date, COUNT(*) AS item_count
               FROM inventory_snapshots s
               LEFT JOIN locations l ON l.id = s.location_id
               WHERE s.company_id = ? AND s.location_id = ?
               GROUP BY s.location_id, l.name, s.snapshot_date
               ORDER BY s.snapshot_date DESC""",
            (company_id, location_id),
            fetch="all",
        )
    else:
        rows = get_db().execute(
            """SELECT s.location_id, l.name AS location_name, s.snapshot_date, COUNT(*) AS item_count
               FROM inventory_snapshots s
               LEFT JOIN locations l ON l.id = s.location_id
               WHERE s.company_id = ?
               GROUP BY s.location_id, l.name, s.snapshot_date
               ORDER BY s.snapshot_date DESC""",
            (company_id,),
            fetch="all",
        )
    return [dict(row) for row in rows] if rows else []


def save_inventory_snapshot(company_id: str, location_id: str, snapshot_date: str, inventory_map: Dict[str, Any], source: str = "manual") -> Dict[str, Any]:
    if not location_id:
        return {"ok": False, "error": "location_id is required"}
    if not snapshot_date:
        return {"ok": False, "error": "snapshot_date is required"}
    if not isinstance(inventory_map, dict):
        return {"ok": False, "error": "inventory must be a map of product_number -> quantity"}

    # Replace full snapshot for consistency with IC3 behavior.
    get_db().execute(
        """DELETE FROM inventory_snapshots
           WHERE company_id = ? AND location_id = ? AND snapshot_date = ?""",
        (company_id, location_id, snapshot_date),
    )

    inserted = 0
    for product_number, quantity in inventory_map.items():
        product_number_text = str(product_number).strip()
        if not product_number_text:
            continue
        quantity_value = float(quantity or 0)
        get_db().execute(
            """INSERT INTO inventory_snapshots
               (id, company_id, location_id, snapshot_date, product_number, quantity, source)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                str(pd.util.hash_pandas_object(pd.Series([company_id, location_id, snapshot_date, product_number_text, quantity_value])).iloc[0]),
                company_id,
                location_id,
                snapshot_date,
                product_number_text,
                quantity_value,
                source,
            ),
        )
        inserted += 1

    return {"ok": True, "inserted": inserted}


def delete_inventory_snapshot(company_id: str, location_id: str, snapshot_date: str) -> Dict[str, Any]:
    changed = get_db().execute(
        """DELETE FROM inventory_snapshots
           WHERE company_id = ? AND location_id = ? AND snapshot_date = ?""",
        (company_id, location_id, snapshot_date),
    )
    if changed < 1:
        return {"ok": False, "error": "Snapshot not found"}
    return {"ok": True, "deleted_rows": changed}


def _parse_inventory_upload_dataframe(frame: pd.DataFrame, default_date: Optional[str]) -> Dict[str, Dict[str, float]]:
    inventories_by_date: Dict[str, Dict[str, float]] = {}
    column_lookup = {str(column).strip().lower(): column for column in frame.columns}

    product_col = None
    quantity_col = None
    date_col = None

    for key, original in column_lookup.items():
        if key in {"product number", "product #", "productnumber", "sku", "product_number"}:
            product_col = original
        if key in {"quantity", "qty", "count"}:
            quantity_col = original
        if key in {"inventory date", "date", "inventory_date", "count date"}:
            date_col = original

    if not product_col or not quantity_col:
        raise ValueError("CSV must include Product Number and Quantity columns")

    for _, row in frame.iterrows():
        product_number = _normalize_product_number(row.get(product_col, ""))
        if not product_number:
            continue
        quantity = float(row.get(quantity_col, 0) or 0)
        row_date = default_date
        if date_col and pd.notna(row.get(date_col)):
            parsed = pd.to_datetime(row.get(date_col), errors="coerce")
            if pd.notna(parsed):
                row_date = parsed.strftime("%Y-%m-%d")
        if not row_date:
            continue
        inventories_by_date.setdefault(row_date, {})[product_number] = quantity

    return inventories_by_date


def upload_inventory_csv(company_id: str, location_id: str, filename: str, file_bytes: bytes, default_date: Optional[str]) -> Dict[str, Any]:
    if not file_bytes:
        return {"ok": False, "error": "File is empty"}
    if not location_id:
        return {"ok": False, "error": "location_id is required"}
    if default_date:
        try:
            default_date = pd.to_datetime(default_date).strftime("%Y-%m-%d")
        except Exception:
            return {"ok": False, "error": "Invalid default date"}

    try:
        frame = _read_upload_dataframe(filename, file_bytes)
    except Exception as exc:
        return {"ok": False, "error": f"Could not parse upload: {exc}"}

    try:
        inventories_by_date = _parse_inventory_upload_dataframe(frame, default_date)
    except Exception as exc:
        return {"ok": False, "error": str(exc)}

    if not inventories_by_date:
        return {"ok": False, "error": "No valid inventory rows found"}

    total_rows = 0
    for snapshot_date, inventory_map in inventories_by_date.items():
        result = save_inventory_snapshot(company_id, location_id, snapshot_date, inventory_map, source="upload")
        if not result["ok"]:
            return result
        total_rows += result["inserted"]

    return {
        "ok": True,
        "saved_dates": sorted(list(inventories_by_date.keys())),
        "saved_dates_count": len(inventories_by_date),
        "matched_count": total_rows,
    }


def upload_products_csv(company_id: str, filename: str, file_bytes: bytes) -> Dict[str, Any]:
    if not file_bytes:
        return {"ok": False, "error": "File is empty"}

    try:
        frame = _read_upload_dataframe(filename, file_bytes)
    except Exception as exc:
        return {"ok": False, "error": f"Could not parse upload: {exc}"}

    column_lookup = {str(column).strip().lower(): column for column in frame.columns}
    number_col = next((column_lookup[key] for key in column_lookup if key in {"product number", "product #", "productnumber", "sku", "product_number"}), None)
    name_col = next((column_lookup[key] for key in column_lookup if key in {"product description", "product name", "description", "name"}), None)
    brand_col = next((column_lookup[key] for key in column_lookup if key in {"product brand", "brand"}), None)
    package_col = next((column_lookup[key] for key in column_lookup if key in {"product package size", "package size", "package"}), None)
    group_col = next((column_lookup[key] for key in column_lookup if key in {"group name", "group"}), None)

    if not number_col or not name_col:
        return {"ok": False, "error": "CSV must include Product Number and Product Description columns"}

    added = 0
    updated = 0
    skipped = 0
    for _, row in frame.iterrows():
        product_number = _normalize_product_number(row.get(number_col, ""))
        name = str(row.get(name_col, "")).strip()
        if not product_number or not name:
            skipped += 1
            continue

        existing = get_db().execute(
            "SELECT id FROM products WHERE company_id = ? AND product_number = ? LIMIT 1",
            (company_id, product_number),
            fetch=True,
        )
        payload = {
            "name": name,
            "product_number": product_number,
            "brand": str(row.get(brand_col, "")).strip() if brand_col else "",
            "package_size": str(row.get(package_col, "")).strip() if package_col else "",
            "group_name": str(row.get(group_col, "")).strip() if group_col else "",
        }
        if existing:
            get_db().execute(
                """UPDATE products
                   SET name = ?, brand = ?, package_size = ?, group_name = ?, updated_at = CURRENT_TIMESTAMP
                   WHERE id = ?""",
                (payload["name"], payload["brand"], payload["package_size"], payload["group_name"], existing["id"]),
            )
            updated += 1
        else:
            existing_by_name = get_db().execute(
                "SELECT id, product_number FROM products WHERE company_id = ? AND LOWER(name) = LOWER(?) LIMIT 1",
                (company_id, name),
                fetch=True,
            )
            if existing_by_name:
                current_number = _normalize_product_number(existing_by_name["product_number"])
                if current_number and current_number != product_number:
                    skipped += 1
                    continue
                get_db().execute(
                    """UPDATE products
                       SET product_number = ?, brand = ?, package_size = ?, group_name = ?, updated_at = CURRENT_TIMESTAMP
                       WHERE id = ?""",
                    (product_number, payload["brand"], payload["package_size"], payload["group_name"], existing_by_name["id"]),
                )
                updated += 1
            else:
                try:
                    create_product(company_id, payload)
                    added += 1
                except Exception:
                    skipped += 1

    return {"ok": True, "added": added, "updated": updated, "skipped": skipped}


def upload_orders_csv(company_id: str, location_id: str, filename: str, file_bytes: bytes, order_date: Optional[str]) -> Dict[str, Any]:
    if not file_bytes:
        return {"ok": False, "error": "File is empty"}
    if not location_id:
        return {"ok": False, "error": "location_id is required"}

    try:
        frame = _read_upload_dataframe(filename, file_bytes)
    except Exception as exc:
        return {"ok": False, "error": f"Could not parse upload: {exc}"}

    if order_date:
        try:
            order_date = pd.to_datetime(order_date).strftime("%Y-%m-%d")
        except Exception:
            return {"ok": False, "error": "Invalid order date"}

    column_lookup = {str(column).strip().lower(): column for column in frame.columns}
    number_col = next((column_lookup[key] for key in column_lookup if key in {"product number", "product #", "productnumber", "sku", "product_number"}), None)
    quantity_col = next((column_lookup[key] for key in column_lookup if key in {"quantity", "qty", "count", "order quantity"}), None)
    date_col = next((column_lookup[key] for key in column_lookup if key in {"order date", "date", "delivery date"}), None)
    if not number_col or not quantity_col:
        return {"ok": False, "error": "CSV must include Product Number and Quantity columns"}

    orders_by_date: Dict[str, Dict[str, float]] = {}
    for _, row in frame.iterrows():
        product_number = _normalize_product_number(row.get(number_col, ""))
        if not product_number:
            continue
        quantity = float(row.get(quantity_col, 0) or 0)
        row_date = order_date
        if date_col and pd.notna(row.get(date_col)):
            parsed = pd.to_datetime(row.get(date_col), errors="coerce")
            if pd.notna(parsed):
                row_date = parsed.strftime("%Y-%m-%d")
        if not row_date:
            continue
        orders_by_date.setdefault(row_date, {})[product_number] = quantity

    if not orders_by_date:
        return {"ok": False, "error": "No valid order rows found"}

    inserted = 0
    for date_key, products in orders_by_date.items():
        for product_number, quantity in products.items():
            get_db().execute(
                """INSERT INTO order_snapshots
                   (id, company_id, location_id, order_date, product_number, quantity, source)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(company_id, location_id, order_date, product_number)
                   DO UPDATE SET quantity = excluded.quantity, source = excluded.source""",
                (
                    str(pd.util.hash_pandas_object(pd.Series([company_id, location_id, date_key, product_number, quantity])).iloc[0]),
                    company_id,
                    location_id,
                    date_key,
                    product_number,
                    quantity,
                    "upload",
                ),
            )
            inserted += 1

    return {"ok": True, "saved_dates": sorted(list(orders_by_date.keys())), "saved_rows": inserted}


def get_recent_invoice_imports(company_id: str, limit: int = 12) -> List[Dict[str, Any]]:
    rows = get_db().execute(
        """SELECT i.import_id, i.filename, i.delivery_date, i.matched_count,
                  i.new_products_created, i.total_products, l.name AS location_name
           FROM invoice_imports i
           LEFT JOIN locations l ON l.id = i.location_id
           WHERE i.company_id = ?
           ORDER BY COALESCE(i.imported_at, i.created_at) DESC
           LIMIT ?""",
        (company_id, limit),
        fetch="all",
    )
    return [dict(row) for row in rows] if rows else []


def get_inventory_dashboard(company_id: str) -> Dict[str, Any]:
    products = list_products(company_id)
    locations = list_locations(company_id)
    selected_location_id = locations[0]["id"] if locations else None
    snapshot_dates = list_snapshot_dates(company_id, selected_location_id)
    selected_date = snapshot_dates[0] if snapshot_dates else None
    snapshot_rows = get_inventory_snapshot(company_id, selected_location_id, selected_date)
    snapshot_count = get_db().execute(
        "SELECT COUNT(*) AS count FROM inventory_snapshots WHERE company_id = ?",
        (company_id,),
        fetch=True,
    )
    order_count = get_db().execute(
        "SELECT COUNT(*) AS count FROM order_snapshots WHERE company_id = ?",
        (company_id,),
        fetch=True,
    )
    invoice_count = get_db().execute(
        "SELECT COUNT(*) AS count FROM invoice_imports WHERE company_id = ?",
        (company_id,),
        fetch=True,
    )
    low_stock = [product for product in products if float(product.get("quantity_in_stock") or 0) <= 0]
    return {
        "products": products,
        "locations": locations,
        "selected_location_id": selected_location_id,
        "snapshot_dates": snapshot_dates,
        "selected_snapshot_date": selected_date,
        "snapshot_rows": snapshot_rows,
        "recent_imports": get_recent_invoice_imports(company_id),
        "product_count": len(products),
        "snapshot_count": snapshot_count["count"] if snapshot_count else 0,
        "order_count": order_count["count"] if order_count else 0,
        "invoice_count": invoice_count["count"] if invoice_count else 0,
        "low_stock_count": len(low_stock),
        "inventory_records": list_inventory_snapshots(company_id, selected_location_id),
    }


def create_product(company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not payload.get("name"):
        return {"ok": False, "error": "Product name is required"}
    product_id = Product.create(company_id, payload)
    return {"ok": True, "product_id": product_id}


def update_product(company_id: str, product_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    changed = Product.update(product_id, company_id, payload)
    if changed < 1:
        return {"ok": False, "error": "Product not found"}
    return {"ok": True}


def list_orders(company_id: str) -> List[Dict[str, Any]]:
    return Order.list_for_company(company_id)


def create_order(company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    order_id = Order.create(company_id, payload)
    return {"ok": True, "order_id": order_id}
