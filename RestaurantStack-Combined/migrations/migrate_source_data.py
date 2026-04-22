"""Import live data from Manager App and Inventory Control 3 into RestaurantStack-Combined."""

from __future__ import annotations

import csv
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Optional


WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from core.database import init_db, get_db
from core.utils import generate_id, safe_dumps_json


MANAGER_ROOT = WORKSPACE_ROOT / "Restaurant Management" / "Manager App"
INVENTORY_ROOT = WORKSPACE_ROOT / "Restaurant Management" / "Inventory Control 3"

MANAGER_DB_PATH = MANAGER_ROOT / "manager_app.db"
MANAGER_COMPANY_DATA = MANAGER_ROOT / "company_data"

IC3_PRODUCT_CSV = INVENTORY_ROOT / "Update - Sept 13th.csv"
IC3_INVENTORY_JSON = INVENTORY_ROOT / "data" / "inventory_database.json"
IC3_ORDERS_JSON = INVENTORY_ROOT / "data" / "orders_database.json"
IC3_INVOICE_LOG_JSON = INVENTORY_ROOT / "data" / "invoice_import_log.json"


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def normalize_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ""):
            return default
        return float(value)
    except (ValueError, TypeError):
        return default


def manager_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(str(MANAGER_DB_PATH))
    conn.row_factory = sqlite3.Row
    return conn


def ensure_user_company_link(db, user_id: str, company_id: str, role: str, permissions: str = None) -> None:
    existing = db.execute(
        "SELECT user_id, company_id FROM user_companies WHERE user_id = ? AND company_id = ?",
        (user_id, company_id),
        fetch=True,
    )
    if existing:
        db.execute(
            "UPDATE user_companies SET role = ?, permissions = COALESCE(?, permissions) WHERE user_id = ? AND company_id = ?",
            (role, permissions, user_id, company_id),
        )
    else:
        db.execute(
            "INSERT INTO user_companies (user_id, company_id, role, permissions) VALUES (?, ?, ?, ?)",
            (user_id, company_id, role, permissions),
        )


def ensure_location(db, company_id: str, name: str, address: str = "", phone: str = "") -> str:
    row = db.execute(
        "SELECT id FROM locations WHERE company_id = ? AND name = ?",
        (company_id, name),
        fetch=True,
    )
    if row:
        return row["id"]

    location_id = generate_id()
    db.execute(
        """INSERT INTO locations (id, company_id, name, address, phone, is_active)
           VALUES (?, ?, ?, ?, ?, 1)""",
        (location_id, company_id, name, address, phone),
    )
    return location_id


def ensure_product(db, company_id: str, row: Dict[str, Any], sort_order: int) -> str:
    product_number = normalize_text(row.get("Product Number") or row.get("product_number"))
    name = normalize_text(row.get("Product Description") or row.get("name"))
    brand = normalize_text(row.get("Product Brand") or row.get("brand"))
    package_size = normalize_text(row.get("Product Package Size") or row.get("package_size"))
    group_name = normalize_text(row.get("Group Name") or row.get("group_name"))
    case_count_type = normalize_text(row.get("Case Count Type") or row.get("case_count_type"))

    existing = None
    if product_number:
        existing = db.execute(
            "SELECT id FROM products WHERE company_id = ? AND product_number = ?",
            (company_id, product_number),
            fetch=True,
        )
    if not existing:
        existing = db.execute(
            "SELECT id FROM products WHERE company_id = ? AND name = ?",
            (company_id, name),
            fetch=True,
        )

    if existing:
        product_id = existing["id"]
        db.execute(
            """UPDATE products
               SET name = ?, product_number = ?, brand = ?, package_size = ?, group_name = ?,
                   case_count_type = ?, sort_order = ?, updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (name, product_number, brand, package_size, group_name, case_count_type, sort_order, product_id),
        )
        return product_id

    product_id = generate_id()
    db.execute(
        """INSERT INTO products
           (id, company_id, name, product_number, brand, package_size, group_name, case_count_type, sort_order, category, is_active)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)""",
        (product_id, company_id, name, product_number, brand, package_size, group_name, case_count_type, sort_order, group_name),
    )
    return product_id


def upsert_employee(db, company_id: str, location_id: Optional[str], employee: Dict[str, Any], active: bool) -> str:
    first_name = normalize_text(employee.get("firstName"))
    last_name = normalize_text(employee.get("lastName"))
    hire_date = employee.get("dateOfHire")
    legacy_id = str(employee.get("id", ""))

    if not first_name and not last_name:
        return ""

    existing = db.execute(
        "SELECT id FROM employees WHERE company_id = ? AND first_name = ? AND last_name = ?",
        (company_id, first_name, last_name),
        fetch=True,
    )
    if existing:
        emp_id = existing["id"]
        db.execute(
            """UPDATE employees
               SET location_id = COALESCE(?, location_id), hire_date = COALESCE(?, hire_date),
                   notes = COALESCE(notes, ''), is_active = ?, updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""".replace("notes = COALESCE(notes, '')", "position = COALESCE(position, '')"),
            (location_id, hire_date, 1 if active else 0, emp_id),
        )
        return emp_id

    emp_id = generate_id()
    db.execute(
        """INSERT INTO employees
           (id, company_id, location_id, first_name, last_name, hire_date, is_active, position, email, phone, certifications)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (emp_id, company_id, location_id, first_name, last_name, hire_date, 1 if active else 0, legacy_id, "", "", "[]"),
    )
    return emp_id


def migrate_manager_app(db, stats: Dict[str, int]) -> str:
    company_id = None
    source_user_id_map: Dict[str, str] = {}
    source_company_id_map: Dict[str, str] = {}
    with manager_connection() as conn:
        cur = conn.cursor()

        companies = cur.execute("SELECT * FROM companies WHERE is_active = 1").fetchall()
        for row in companies:
            existing_company = db.execute(
                "SELECT id FROM companies WHERE id = ? OR name = ?",
                (row["id"], row["name"]),
                fetch=True,
            )
            target_company_id = existing_company["id"] if existing_company else row["id"]
            db.execute(
                """INSERT INTO companies (id, name, logo_path, address, phone, email, website, tax_id, settings, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       name=excluded.name,
                       logo_path=excluded.logo_path,
                       address=excluded.address,
                       phone=excluded.phone,
                       email=excluded.email,
                       website=excluded.website,
                       tax_id=excluded.tax_id,
                       settings=excluded.settings,
                       is_active=excluded.is_active,
                       updated_at=CURRENT_TIMESTAMP""",
                (
                    target_company_id, row["name"], row["logo_path"], row["address"], row["phone"], row["email"],
                    row["website"], row["tax_id"], row["settings"], row["is_active"],
                ),
            )
            source_company_id_map[row["id"]] = target_company_id
            company_id = target_company_id
            stats["manager_companies"] += 1

        users = cur.execute("SELECT * FROM users WHERE is_active = 1").fetchall()
        for row in users:
            existing_user = db.execute(
                "SELECT id FROM users WHERE id = ? OR username = ? OR email = ?",
                (row["id"], row["username"], row["email"]),
                fetch=True,
            )
            target_user_id = existing_user["id"] if existing_user else row["id"]
            db.execute(
                """INSERT INTO users
                   (id, username, email, password_hash, password_salt, full_name, phone, is_system_admin, is_active,
                    failed_login_attempts, account_locked_until, accepted_terms_date, email_verification_token)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       username=excluded.username,
                       email=excluded.email,
                       password_hash=excluded.password_hash,
                       password_salt=excluded.password_salt,
                       full_name=excluded.full_name,
                       phone=excluded.phone,
                       is_system_admin=excluded.is_system_admin,
                       is_active=excluded.is_active,
                       failed_login_attempts=excluded.failed_login_attempts,
                       account_locked_until=excluded.account_locked_until,
                       accepted_terms_date=excluded.accepted_terms_date,
                       email_verification_token=excluded.email_verification_token,
                       updated_at=CURRENT_TIMESTAMP""",
                (
                    target_user_id, row["username"], row["email"], row["password_hash"], row["password_salt"],
                    row["full_name"], row["phone"], row["is_system_admin"], row["is_active"],
                    row["failed_login_attempts"], row["account_locked_until"], row["accepted_terms_date"], row["email_verification_token"],
                ),
            )
            source_user_id_map[row["id"]] = target_user_id
            stats["manager_users"] += 1

        links = cur.execute("SELECT * FROM user_companies WHERE is_active = 1").fetchall()
        for row in links:
            ensure_user_company_link(
                db,
                source_user_id_map.get(row["user_id"], row["user_id"]),
                source_company_id_map.get(row["company_id"], row["company_id"]),
                row["role"],
                row["permissions"],
            )
            stats["manager_user_companies"] += 1

        locations = cur.execute("SELECT * FROM locations WHERE is_active = 1").fetchall()
        for row in locations:
            db.execute(
                """INSERT INTO locations (id, company_id, name, address, phone, manager_user_id, is_active)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                       company_id=excluded.company_id,
                       name=excluded.name,
                       address=excluded.address,
                       phone=excluded.phone,
                       manager_user_id=excluded.manager_user_id,
                       is_active=excluded.is_active,
                       updated_at=CURRENT_TIMESTAMP""",
                (
                    row["id"],
                    source_company_id_map.get(row["company_id"], row["company_id"]),
                    row["name"], row["address"], row["phone"],
                    source_user_id_map.get(row["manager_user_id"], row["manager_user_id"]),
                    row["is_active"],
                ),
            )
            stats["manager_locations"] += 1

    if not company_id:
        raise RuntimeError("No active company found in Manager App source data")

    # Attach arnoldrjr to migrated company so the user can work inside migrated data immediately.
    arnold = db.execute(
        "SELECT id FROM users WHERE username = ? COLLATE NOCASE",
        ("arnoldrjr",),
        fetch=True,
    )
    if arnold:
        ensure_user_company_link(db, arnold["id"], company_id, "business_admin", '{"admin": true}')

    # Import file-based employees for the migrated company.
    company_dir = MANAGER_COMPANY_DATA / company_id
    employees_json = company_dir / "employees.json"
    if employees_json.exists():
        employee_data = json.loads(employees_json.read_text(encoding="utf-8"))
        for employee in employee_data.get("employees", []):
            if normalize_text(employee.get("firstName")).lower() == "first name":
                continue
            if upsert_employee(db, company_id, None, employee, True):
                stats["manager_employees_active"] += 1
        for employee in employee_data.get("removedEmployees", []):
            if upsert_employee(db, company_id, None, employee, False):
                stats["manager_employees_removed"] += 1

    return company_id


def migrate_inventory_control(company_id: str, db, stats: Dict[str, int]) -> None:
    kingsville_id = ensure_location(db, company_id, "Kingsville")
    alice_id = ensure_location(db, company_id, "Alice")
    location_map = {
        "Kingsville": kingsville_id,
        "Alice": alice_id,
    }

    with IC3_PRODUCT_CSV.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        for idx, row in enumerate(reader):
            if normalize_text(row.get("Product Number")) in ("", "0"):
                continue
            ensure_product(db, company_id, row, idx)
            stats["inventory_products"] += 1

    inventory_data = json.loads(IC3_INVENTORY_JSON.read_text(encoding="utf-8"))
    for location_name, date_map in inventory_data.items():
        location_id = location_map.get(location_name) or ensure_location(db, company_id, location_name)
        for snapshot_date, product_map in date_map.items():
            for product_number, quantity in product_map.items():
                db.execute(
                    """INSERT INTO inventory_snapshots
                       (id, company_id, location_id, snapshot_date, product_number, quantity, source)
                       VALUES (?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(company_id, location_id, snapshot_date, product_number)
                       DO UPDATE SET quantity=excluded.quantity, source=excluded.source""",
                    (generate_id(), company_id, location_id, snapshot_date, str(product_number), normalize_float(quantity), "inventory_control_3"),
                )
                stats["inventory_snapshots"] += 1

    orders_data = json.loads(IC3_ORDERS_JSON.read_text(encoding="utf-8"))
    for location_name, date_map in orders_data.items():
        location_id = location_map.get(location_name) or ensure_location(db, company_id, location_name)
        for order_date, product_map in date_map.items():
            if not isinstance(product_map, dict):
                continue
            # keep raw order snapshot table
            for product_number, quantity in product_map.items():
                db.execute(
                    """INSERT INTO order_snapshots
                       (id, company_id, location_id, order_date, product_number, quantity, source)
                       VALUES (?, ?, ?, ?, ?, ?, ?)
                       ON CONFLICT(company_id, location_id, order_date, product_number)
                       DO UPDATE SET quantity=excluded.quantity, source=excluded.source""",
                    (generate_id(), company_id, location_id, order_date, str(product_number), normalize_float(quantity), "inventory_control_3"),
                )
                stats["inventory_order_snapshots"] += 1

            # also maintain a per-date order row for current combined app routes
            order_id = db.execute(
                "SELECT id FROM orders WHERE company_id = ? AND location_id = ? AND date(order_date) = date(?) AND vendor = ?",
                (company_id, location_id, order_date, "Imported IC3 Order Snapshot"),
                fetch=True,
            )
            payload = safe_dumps_json(product_map)
            total_quantity = sum(normalize_float(q) for q in product_map.values())
            if order_id:
                db.execute(
                    "UPDATE orders SET order_items = ?, total_price = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (payload, total_quantity, order_id["id"]),
                )
            else:
                db.execute(
                    """INSERT INTO orders
                       (id, company_id, location_id, order_date, order_items, total_price, status, vendor, notes)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        generate_id(), company_id, location_id, order_date, payload,
                        total_quantity, "imported", "Imported IC3 Order Snapshot", "Migrated from Inventory Control 3",
                    ),
                )
                stats["inventory_orders"] += 1

    invoice_log = json.loads(IC3_INVOICE_LOG_JSON.read_text(encoding="utf-8"))
    for item in invoice_log:
        location_id = location_map.get(item.get("location")) if item.get("location") else None
        import_id = normalize_text(item.get("import_id")) or generate_id()
        metadata = dict(item)
        db.execute(
            """INSERT INTO invoice_imports
               (id, company_id, location_id, import_id, filename, delivery_date, imported_at,
                matched_count, new_products_created, total_products, metadata)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(company_id, import_id) DO UPDATE SET
                   filename=excluded.filename,
                   delivery_date=excluded.delivery_date,
                   imported_at=excluded.imported_at,
                   matched_count=excluded.matched_count,
                   new_products_created=excluded.new_products_created,
                   total_products=excluded.total_products,
                   metadata=excluded.metadata""",
            (
                generate_id(), company_id, location_id, import_id, item.get("filename"), item.get("delivery_date"),
                item.get("timestamp"), item.get("matched_count"), item.get("new_products_created"),
                item.get("total_products"), safe_dumps_json(metadata),
            ),
        )
        stats["inventory_invoice_imports"] += 1


def count_table(db, table_name: str) -> int:
    return db.execute(f"SELECT COUNT(*) AS c FROM {table_name}", fetch=True)["c"]


def migrate() -> Dict[str, Any]:
    init_db()
    db = get_db()
    stats = {
        "manager_users": 0,
        "manager_companies": 0,
        "manager_user_companies": 0,
        "manager_locations": 0,
        "manager_employees_active": 0,
        "manager_employees_removed": 0,
        "inventory_products": 0,
        "inventory_snapshots": 0,
        "inventory_orders": 0,
        "inventory_order_snapshots": 0,
        "inventory_invoice_imports": 0,
    }

    run_id = generate_id()
    db.execute(
        "INSERT INTO import_runs (id, source_name, notes) VALUES (?, ?, ?)",
        (run_id, "manager_app+inventory_control_3", "Started migration"),
    )

    company_id = migrate_manager_app(db, stats)
    migrate_inventory_control(company_id, db, stats)

    summary = {
        "stats": stats,
        "current_counts": {
            "users": count_table(db, "users"),
            "companies": count_table(db, "companies"),
            "user_companies": count_table(db, "user_companies"),
            "locations": count_table(db, "locations"),
            "employees": count_table(db, "employees"),
            "products": count_table(db, "products"),
            "inventory_snapshots": count_table(db, "inventory_snapshots"),
            "orders": count_table(db, "orders"),
            "order_snapshots": count_table(db, "order_snapshots"),
            "invoice_imports": count_table(db, "invoice_imports"),
        },
        "company_id_used_for_inventory": company_id,
    }

    db.execute(
        "UPDATE import_runs SET completed_at = ?, stats_json = ?, notes = ? WHERE id = ?",
        (datetime.utcnow().isoformat(), safe_dumps_json(summary), "Completed migration", run_id),
    )
    return summary


if __name__ == "__main__":
    result = migrate()
    print(json.dumps(result, indent=2))