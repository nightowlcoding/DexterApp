"""Database model helpers for RestaurantStack-Combined app."""

from typing import Any, Dict, List, Optional
from core.database import get_db
from core.utils import generate_id, safe_dumps_json, safe_loads_json


class BaseModel:
    table_name = ""

    @classmethod
    def get_by_id(cls, entity_id: str) -> Optional[Dict[str, Any]]:
        row = get_db().execute(
            f"SELECT * FROM {cls.table_name} WHERE id = ?",
            (entity_id,),
            fetch=True,
        )
        return dict(row) if row else None


class Product(BaseModel):
    table_name = "products"

    @classmethod
    def list_for_company(cls, company_id: str) -> List[Dict[str, Any]]:
        rows = get_db().execute(
            """SELECT * FROM products
               WHERE company_id = ? AND is_active = 1
               ORDER BY name""",
            (company_id,),
            fetch="all",
        )
        return [dict(r) for r in rows] if rows else []

    @classmethod
    def create(cls, company_id: str, payload: Dict[str, Any]) -> str:
        product_id = generate_id()
        get_db().execute(
            """INSERT INTO products
               (id, company_id, name, category, unit_cost, unit_price, quantity_in_stock, reorder_level, supplier, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                product_id,
                company_id,
                payload.get("name", ""),
                payload.get("category", ""),
                float(payload.get("unit_cost", 0) or 0),
                float(payload.get("unit_price", 0) or 0),
                float(payload.get("quantity_in_stock", 0) or 0),
                float(payload.get("reorder_level", 0) or 0),
                payload.get("supplier", ""),
                payload.get("notes", ""),
            ),
        )
        return product_id

    @classmethod
    def update(cls, product_id: str, company_id: str, payload: Dict[str, Any]) -> int:
        return get_db().execute(
            """UPDATE products
               SET name=?, category=?, unit_cost=?, unit_price=?, quantity_in_stock=?,
                   reorder_level=?, supplier=?, notes=?, updated_at=CURRENT_TIMESTAMP
               WHERE id=? AND company_id=?""",
            (
                payload.get("name", ""),
                payload.get("category", ""),
                float(payload.get("unit_cost", 0) or 0),
                float(payload.get("unit_price", 0) or 0),
                float(payload.get("quantity_in_stock", 0) or 0),
                float(payload.get("reorder_level", 0) or 0),
                payload.get("supplier", ""),
                payload.get("notes", ""),
                product_id,
                company_id,
            ),
        )


class Order(BaseModel):
    table_name = "orders"

    @classmethod
    def list_for_company(cls, company_id: str) -> List[Dict[str, Any]]:
        rows = get_db().execute(
            """SELECT * FROM orders
               WHERE company_id = ?
               ORDER BY created_at DESC""",
            (company_id,),
            fetch="all",
        )
        data = [dict(r) for r in rows] if rows else []
        for row in data:
            row["order_items"] = safe_loads_json(row.get("order_items"), default=[])
        return data

    @classmethod
    def create(cls, company_id: str, payload: Dict[str, Any]) -> str:
        order_id = generate_id()
        items = payload.get("order_items", [])
        total = float(payload.get("total_price", 0) or 0)
        get_db().execute(
            """INSERT INTO orders
               (id, company_id, location_id, order_items, total_price, status, vendor, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                order_id,
                company_id,
                payload.get("location_id"),
                safe_dumps_json(items),
                total,
                payload.get("status", "pending"),
                payload.get("vendor", ""),
                payload.get("notes", ""),
            ),
        )
        return order_id


class Employee(BaseModel):
    table_name = "employees"

    @classmethod
    def list_for_company(cls, company_id: str) -> List[Dict[str, Any]]:
        rows = get_db().execute(
            """SELECT * FROM employees
               WHERE company_id = ? AND is_active = 1
               ORDER BY last_name, first_name""",
            (company_id,),
            fetch="all",
        )
        data = [dict(r) for r in rows] if rows else []
        for row in data:
            row["certifications"] = safe_loads_json(row.get("certifications"), default=[])
        return data

    @classmethod
    def create(cls, company_id: str, payload: Dict[str, Any]) -> str:
        emp_id = generate_id()
        get_db().execute(
            """INSERT INTO employees
               (id, company_id, location_id, first_name, last_name, email, phone, position, certifications, hire_date)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                emp_id,
                company_id,
                payload.get("location_id"),
                payload.get("first_name", ""),
                payload.get("last_name", ""),
                payload.get("email", ""),
                payload.get("phone", ""),
                payload.get("position", ""),
                safe_dumps_json(payload.get("certifications", [])),
                payload.get("hire_date"),
            ),
        )
        return emp_id


class DailyLog(BaseModel):
    table_name = "daily_logs"

    @classmethod
    def create(cls, company_id: str, payload: Dict[str, Any]) -> str:
        log_id = generate_id()
        get_db().execute(
            """INSERT INTO daily_logs
               (id, company_id, location_id, employee_id, log_date, shift, sales_by_category, total_sales, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                log_id,
                company_id,
                payload.get("location_id"),
                payload.get("employee_id"),
                payload.get("log_date"),
                payload.get("shift", ""),
                safe_dumps_json(payload.get("sales_by_category", {})),
                float(payload.get("total_sales", 0) or 0),
                payload.get("notes", ""),
            ),
        )
        return log_id


class CashEntry(BaseModel):
    table_name = "cash_entries"

    @classmethod
    def create(cls, company_id: str, payload: Dict[str, Any]) -> str:
        entry_id = generate_id()
        get_db().execute(
            """INSERT INTO cash_entries
               (id, company_id, location_id, entry_date, shift, coins, bills, credit_cards, total_cash, notes)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                entry_id,
                company_id,
                payload.get("location_id"),
                payload.get("entry_date"),
                payload.get("shift", ""),
                safe_dumps_json(payload.get("coins", {})),
                safe_dumps_json(payload.get("bills", {})),
                safe_dumps_json(payload.get("credit_cards", {})),
                float(payload.get("total_cash", 0) or 0),
                payload.get("notes", ""),
            ),
        )
        return entry_id
