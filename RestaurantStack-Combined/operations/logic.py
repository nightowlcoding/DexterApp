"""Business logic for operations module."""

from datetime import datetime
from typing import Any, Dict, List, Optional

import pandas as pd

from core.database import get_db
from core.models import Employee, DailyLog, CashEntry
from core.utils import generate_id, safe_dumps_json, safe_loads_json


def list_employees(company_id: str) -> List[Dict[str, Any]]:
    return Employee.list_for_company(company_id)


def list_locations(company_id: str) -> List[Dict[str, Any]]:
    rows = get_db().execute(
        """SELECT * FROM locations
           WHERE company_id = ? AND is_active = 1
           ORDER BY name""",
        (company_id,),
        fetch="all",
    )
    return [dict(row) for row in rows] if rows else []


def get_company(company_id: str) -> Optional[Dict[str, Any]]:
    row = get_db().execute(
        "SELECT * FROM companies WHERE id = ?",
        (company_id,),
        fetch=True,
    )
    return dict(row) if row else None


def get_company_users(company_id: str) -> List[Dict[str, Any]]:
    rows = get_db().execute(
        """SELECT u.id, u.username, u.email, u.full_name, uc.role
           FROM users u
           JOIN user_companies uc ON uc.user_id = u.id
           WHERE uc.company_id = ?
           ORDER BY COALESCE(u.full_name, u.username)""",
        (company_id,),
        fetch="all",
    )
    return [dict(row) for row in rows] if rows else []


def get_recent_activity(company_id: str, limit: int = 10) -> List[Dict[str, Any]]:
    rows = get_db().execute(
        """SELECT a.timestamp, a.action, a.details, u.username
           FROM audit_log a
           LEFT JOIN users u ON u.id = a.user_id
           WHERE a.company_id = ?
           ORDER BY a.timestamp DESC
           LIMIT ?""",
        (company_id, limit),
        fetch="all",
    )
    return [dict(row) for row in rows] if rows else []


def get_dashboard_data(company_id: str) -> Dict[str, Any]:
    today = datetime.now().strftime("%Y-%m-%d")
    company = get_company(company_id)
    users = get_company_users(company_id)
    locations = list_locations(company_id)
    recent_logs = get_recent_activity(company_id)
    daily_log = load_daily_log(company_id, today, locations[0]["id"] if locations else None)
    today_sales = float((daily_log or {}).get("total_sales") or 0)
    cash_on_hand = float((daily_log or {}).get("drawer_total") or 0)
    return {
        "company": company,
        "users": users,
        "user_count": len(users),
        "location_count": len(locations),
        "recent_logs": recent_logs,
        "today_sales": today_sales,
        "cash_on_hand": cash_on_hand,
        "today": today,
    }


def add_employee(company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not payload.get("first_name") or not payload.get("last_name"):
        return {"ok": False, "error": "First and last name are required"}
    employee_id = Employee.create(company_id, payload)
    return {"ok": True, "employee_id": employee_id}


def get_employee_name_options(company_id: str) -> List[str]:
    employees = list_employees(company_id)
    names = []
    for employee in employees:
        full_name = f"{employee.get('first_name', '').strip()} {employee.get('last_name', '').strip()}".strip()
        if full_name:
            names.append(full_name)
    return sorted(set(names))


def list_employee_records(company_id: str, location_id: Optional[str] = None, include_inactive: bool = False) -> List[Dict[str, Any]]:
    query = """
        SELECT *
        FROM employees
        WHERE company_id = ?
    """
    params: List[Any] = [company_id]
    if location_id:
        query += " AND location_id = ?"
        params.append(location_id)
    if not include_inactive:
        query += " AND is_active = 1"
    query += " ORDER BY is_active DESC, last_name, first_name"
    rows = get_db().execute(query, tuple(params), fetch="all")
    return [dict(row) for row in rows] if rows else []


def add_employee_record(company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    first_name = str(payload.get("first_name") or payload.get("firstName") or "").strip()
    last_name = str(payload.get("last_name") or payload.get("lastName") or "").strip()
    hire_date = payload.get("hire_date") or payload.get("dateOfHire")
    location_id = payload.get("location_id")

    if not first_name or not last_name:
        return {"ok": False, "error": "First and last name are required"}

    existing = get_db().execute(
        """SELECT id, is_active FROM employees
           WHERE company_id = ? AND COALESCE(location_id, '') = COALESCE(?, '')
             AND lower(first_name) = lower(?) AND lower(last_name) = lower(?)
           LIMIT 1""",
        (company_id, location_id, first_name, last_name),
        fetch=True,
    )
    if existing:
        if int(existing["is_active"] or 0) == 1:
            return {"ok": False, "error": "Employee already exists"}
        get_db().execute(
            """UPDATE employees
               SET is_active = 1, hire_date = COALESCE(?, hire_date), updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (hire_date, existing["id"]),
        )
        return {"ok": True, "employee_id": existing["id"], "reactivated": True}

    employee_id = Employee.create(
        company_id,
        {
            "location_id": location_id,
            "first_name": first_name,
            "last_name": last_name,
            "hire_date": hire_date,
        },
    )
    return {"ok": True, "employee_id": employee_id, "reactivated": False}


def remove_employee_record(company_id: str, employee_id: str) -> Dict[str, Any]:
    changed = get_db().execute(
        """UPDATE employees
           SET is_active = 0, updated_at = CURRENT_TIMESTAMP
           WHERE id = ? AND company_id = ?""",
        (employee_id, company_id),
    )
    if changed < 1:
        return {"ok": False, "error": "Employee not found"}
    return {"ok": True}


def restore_employee_record(company_id: str, employee_id: str) -> Dict[str, Any]:
    changed = get_db().execute(
        """UPDATE employees
           SET is_active = 1, updated_at = CURRENT_TIMESTAMP
           WHERE id = ? AND company_id = ?""",
        (employee_id, company_id),
    )
    if changed < 1:
        return {"ok": False, "error": "Employee not found"}
    return {"ok": True}


def import_employee_records(company_id: str, location_id: Optional[str], filename: str, file_bytes: bytes) -> Dict[str, Any]:
    if not file_bytes:
        return {"ok": False, "error": "File is empty"}

    lower_name = filename.lower()
    try:
        if lower_name.endswith(".csv"):
            frame = pd.read_csv(pd.io.common.BytesIO(file_bytes))
        else:
            frame = pd.read_excel(pd.io.common.BytesIO(file_bytes))
    except Exception as exc:
        return {"ok": False, "error": f"Could not parse file: {exc}"}

    column_map: Dict[str, str] = {}
    for column in frame.columns:
        key = str(column).strip().lower().replace("_", " ")
        column_map[key] = column

    def find_column(candidates: List[str]) -> Optional[str]:
        for candidate in candidates:
            if candidate in column_map:
                return column_map[candidate]
        return None

    first_col = find_column(["first name", "firstname", "first"])
    last_col = find_column(["last name", "lastname", "last"])
    date_col = find_column(["date of hire", "hire date", "date hired", "date"])

    if not first_col or not last_col:
        return {"ok": False, "error": "Missing first/last name columns"}

    added = 0
    skipped = 0
    errors = 0
    for _, row in frame.iterrows():
        first_name = str(row.get(first_col, "")).strip()
        last_name = str(row.get(last_col, "")).strip()
        hire_date = None
        if date_col and pd.notna(row.get(date_col)):
            try:
                hire_date = pd.to_datetime(row.get(date_col)).strftime("%Y-%m-%d")
            except Exception:
                hire_date = None
        if not first_name or not last_name:
            skipped += 1
            continue
        result = add_employee_record(
            company_id,
            {
                "first_name": first_name,
                "last_name": last_name,
                "hire_date": hire_date,
                "location_id": location_id,
            },
        )
        if result["ok"]:
            added += 1
        elif "already exists" in result.get("error", ""):
            skipped += 1
        else:
            errors += 1

    return {
        "ok": True,
        "added": added,
        "skipped": skipped,
        "errors": errors,
        "rows": int(frame.shape[0]),
    }


def get_available_log_dates(company_id: str, location_id: Optional[str]) -> List[str]:
    if location_id:
        rows = get_db().execute(
            """SELECT DISTINCT log_date FROM daily_logs
               WHERE company_id = ? AND location_id = ?
               ORDER BY log_date DESC""",
            (company_id, location_id),
            fetch="all",
        )
    else:
        rows = get_db().execute(
            """SELECT DISTINCT log_date FROM daily_logs
               WHERE company_id = ?
               ORDER BY log_date DESC""",
            (company_id,),
            fetch="all",
        )
    return [row["log_date"] for row in rows] if rows else []


def _fetch_logs_for_period(company_id: str, location_id: Optional[str], start_date: Optional[str], end_date: Optional[str]) -> List[Dict[str, Any]]:
    query = "SELECT * FROM daily_logs WHERE company_id = ?"
    params: List[Any] = [company_id]
    if location_id:
        query += " AND location_id = ?"
        params.append(location_id)
    if start_date:
        query += " AND log_date >= ?"
        params.append(start_date)
    if end_date:
        query += " AND log_date <= ?"
        params.append(end_date)
    query += " ORDER BY log_date DESC, shift"
    rows = get_db().execute(query, tuple(params), fetch="all")
    return [dict(row) for row in rows] if rows else []


def get_daily_summary_report(company_id: str, location_id: Optional[str], start_date: Optional[str], end_date: Optional[str], shift_filter: str = "Full") -> List[Dict[str, Any]]:
    logs = _fetch_logs_for_period(company_id, location_id, start_date, end_date)
    grouped: Dict[str, Dict[str, Any]] = {}

    for log in logs:
        payload = safe_loads_json(log.get("sales_by_category"), default={}) or {}
        entries = payload.get("employees", []) or []
        if shift_filter != "Full":
            entries = [entry for entry in entries if str(entry.get("shift", "Day")) == shift_filter]
        if not entries and shift_filter != "Full":
            continue

        date_key = log["log_date"]
        if date_key not in grouped:
            grouped[date_key] = {
                "date": date_key,
                "shift": "Full" if shift_filter == "Full" else shift_filter,
                "employees": 0,
                "total_sales": 0.0,
                "total_cash": 0.0,
                "total_credit": 0.0,
                "total_tips": 0.0,
                "total_cash_adjustments": 0.0,
                "deposit": 0.0,
                "beer": 0.0,
                "liquor": 0.0,
                "wine": 0.0,
                "food": 0.0,
                "voids": 0.0,
                "tip_percentage": 0.0,
                "void_percentage": 0.0,
            }

        summary = grouped[date_key]
        summary["employees"] += len(entries)
        summary["beer"] += sum(float(entry.get("beer", 0) or 0) for entry in entries)
        summary["liquor"] += sum(float(entry.get("liquor", 0) or 0) for entry in entries)
        summary["wine"] += sum(float(entry.get("wine", 0) or 0) for entry in entries)
        summary["food"] += sum(float(entry.get("food", 0) or 0) for entry in entries)
        summary["total_cash"] += sum(float(entry.get("cash", 0) or 0) for entry in entries)
        summary["total_tips"] += sum(float(entry.get("cc_tips", 0) or 0) for entry in entries)
        summary["voids"] += sum(float(entry.get("voids", 0) or 0) for entry in entries)
        summary["total_credit"] += sum(
            float(entry.get("visa", 0) or 0)
            + float(entry.get("mastercard", 0) or 0)
            + float(entry.get("amex", 0) or 0)
            + float(entry.get("discover", 0) or 0)
            for entry in entries
        )

        deductions = payload.get("deductions", []) or []
        summary["total_cash_adjustments"] += sum(float(item.get("amount", 0) or 0) for item in deductions)
        summary["deposit"] += float(payload.get("deposit_amount", 0) or 0)

    results = []
    for _, item in grouped.items():
        item["total_sales"] = item["beer"] + item["liquor"] + item["wine"] + item["food"]
        item["tip_percentage"] = round((item["total_tips"] / item["total_sales"] * 100), 2) if item["total_sales"] else 0.0
        item["void_percentage"] = round((item["voids"] / item["total_sales"] * 100), 2) if item["total_sales"] else 0.0
        for key in [
            "total_sales", "total_cash", "total_credit", "total_tips", "total_cash_adjustments",
            "deposit", "beer", "liquor", "wine", "food", "voids",
        ]:
            item[key] = round(float(item[key]), 2)
        results.append(item)

    results.sort(key=lambda row: row["date"], reverse=True)
    return results


def get_cash_deductions_report(company_id: str, location_id: Optional[str], start_date: Optional[str], end_date: Optional[str]) -> Dict[str, Any]:
    logs = _fetch_logs_for_period(company_id, location_id, start_date, end_date)
    grouped: Dict[str, float] = {}
    for log in logs:
        payload = safe_loads_json(log.get("sales_by_category"), default={}) or {}
        deductions = payload.get("deductions", []) or []
        grouped.setdefault(log["log_date"], 0.0)
        grouped[log["log_date"]] += sum(float(item.get("amount", 0) or 0) for item in deductions)

    daily = [{"date": date_key, "deductions": round(amount, 2)} for date_key, amount in grouped.items()]
    daily.sort(key=lambda row: row["date"], reverse=True)
    return {
        "total_deductions": round(sum(item["deductions"] for item in daily), 2),
        "daily": daily,
    }


def get_employee_performance_report(
    company_id: str,
    location_id: Optional[str],
    start_date: Optional[str],
    end_date: Optional[str],
    shift_filter: str = "Full",
    employee_name: str = "",
) -> List[Dict[str, Any]]:
    logs = _fetch_logs_for_period(company_id, location_id, start_date, end_date)
    employee_name = (employee_name or "").strip().lower()
    stats: Dict[str, Dict[str, Any]] = {}

    for log in logs:
        payload = safe_loads_json(log.get("sales_by_category"), default={}) or {}
        entries = payload.get("employees", []) or []
        for entry in entries:
            shift = str(entry.get("shift", "Day"))
            if shift_filter != "Full" and shift != shift_filter:
                continue

            name = str(entry.get("name", "")).strip()
            if not name:
                continue
            if employee_name and name.lower() != employee_name:
                continue

            if name not in stats:
                stats[name] = {
                    "name": name,
                    "shifts_worked": 0,
                    "total_sales": 0.0,
                    "total_cash": 0.0,
                    "total_credit": 0.0,
                    "total_tips": 0.0,
                    "total_voids": 0.0,
                    "total_beer": 0.0,
                    "total_liquor": 0.0,
                    "total_wine": 0.0,
                    "total_food": 0.0,
                    "avg_sales": 0.0,
                    "tip_percentage": 0.0,
                }
            row = stats[name]
            sales = (
                float(entry.get("beer", 0) or 0)
                + float(entry.get("liquor", 0) or 0)
                + float(entry.get("wine", 0) or 0)
                + float(entry.get("food", 0) or 0)
            )
            row["shifts_worked"] += 1
            row["total_sales"] += sales
            row["total_cash"] += float(entry.get("cash", 0) or 0)
            row["total_credit"] += (
                float(entry.get("visa", 0) or 0)
                + float(entry.get("mastercard", 0) or 0)
                + float(entry.get("amex", 0) or 0)
                + float(entry.get("discover", 0) or 0)
            )
            row["total_tips"] += float(entry.get("cc_tips", 0) or 0)
            row["total_voids"] += float(entry.get("voids", 0) or 0)
            row["total_beer"] += float(entry.get("beer", 0) or 0)
            row["total_liquor"] += float(entry.get("liquor", 0) or 0)
            row["total_wine"] += float(entry.get("wine", 0) or 0)
            row["total_food"] += float(entry.get("food", 0) or 0)

    results: List[Dict[str, Any]] = []
    for item in stats.values():
        if item["shifts_worked"]:
            item["avg_sales"] = round(item["total_sales"] / item["shifts_worked"], 2)
        item["tip_percentage"] = round((item["total_tips"] / item["total_sales"] * 100), 2) if item["total_sales"] else 0.0
        for key in [
            "total_sales", "total_cash", "total_credit", "total_tips",
            "total_voids", "total_beer", "total_liquor", "total_wine", "total_food",
        ]:
            item[key] = round(float(item[key]), 2)
        results.append(item)

    results.sort(key=lambda row: row["total_sales"], reverse=True)
    return results


def load_daily_log(company_id: str, log_date: str, location_id: Optional[str]) -> Optional[Dict[str, Any]]:
    if not location_id:
        return None

    row = get_db().execute(
        """SELECT * FROM daily_logs
           WHERE company_id = ? AND location_id = ? AND log_date = ?
           ORDER BY updated_at DESC, created_at DESC
           LIMIT 1""",
        (company_id, location_id, log_date),
        fetch=True,
    )
    if not row:
        return None

    data = dict(row)
    payload = safe_loads_json(data.get("sales_by_category"), default={}) or {}
    employee_entries = payload.get("employees", [])
    cash_drawer = payload.get("cash_drawer", {})
    deductions = payload.get("deductions", [])

    deduction_descs = [item.get("description", "") for item in deductions]
    deduction_locations = [item.get("location", "") for item in deductions]
    deduction_amounts = [item.get("amount", 0) for item in deductions]

    return {
        "id": data["id"],
        "date": data["log_date"],
        "shift": data.get("shift") or "Day",
        "notes": data.get("notes") or "",
        "employees": employee_entries,
        "total_sales": float(data.get("total_sales") or 0),
        "deposit_amount": float(payload.get("deposit_amount") or 0),
        "drawer_total": float(payload.get("drawer_total") or cash_drawer.get("drawer_total") or 0),
        "pennies": cash_drawer.get("pennies", 0),
        "nickels": cash_drawer.get("nickels", 0),
        "dimes": cash_drawer.get("dimes", 0),
        "quarters": cash_drawer.get("quarters", 0),
        "ones": cash_drawer.get("ones", 0),
        "fives": cash_drawer.get("fives", 0),
        "tens": cash_drawer.get("tens", 0),
        "twenties": cash_drawer.get("twenties", 0),
        "fifties": cash_drawer.get("fifties", 0),
        "hundreds": cash_drawer.get("hundreds", 0),
        "deduction_descs": deduction_descs,
        "deduction_locations": deduction_locations,
        "deduction_amounts": deduction_amounts,
    }


def save_daily_log(company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    log_date = payload.get("date") or payload.get("log_date")
    location_id = payload.get("location_id")
    if not log_date:
        return {"ok": False, "error": "date is required"}
    if not location_id:
        return {"ok": False, "error": "location_id is required"}

    employees = payload.get("employees", []) or []
    deduction_descs = payload.get("deduction_descs", []) or []
    deduction_locations = payload.get("deduction_locations", []) or []
    deduction_amounts = payload.get("deduction_amounts", []) or []

    deductions = []
    for index, description in enumerate(deduction_descs):
        if not str(description).strip():
            continue
        deductions.append(
            {
                "description": str(description).strip(),
                "location": str(deduction_locations[index]).strip() if index < len(deduction_locations) else "",
                "amount": float(deduction_amounts[index] or 0),
            }
        )

    total_sales = sum(
        float(item.get("beer", 0) or 0)
        + float(item.get("liquor", 0) or 0)
        + float(item.get("wine", 0) or 0)
        + float(item.get("food", 0) or 0)
        for item in employees
    )

    cash_drawer = {
        "pennies": float(payload.get("pennies", 0) or 0),
        "nickels": float(payload.get("nickels", 0) or 0),
        "dimes": float(payload.get("dimes", 0) or 0),
        "quarters": float(payload.get("quarters", 0) or 0),
        "ones": float(payload.get("ones", 0) or 0),
        "fives": float(payload.get("fives", 0) or 0),
        "tens": float(payload.get("tens", 0) or 0),
        "twenties": float(payload.get("twenties", 0) or 0),
        "fifties": float(payload.get("fifties", 0) or 0),
        "hundreds": float(payload.get("hundreds", 0) or 0),
        "drawer_total": float(payload.get("drawer_total", 0) or 0),
    }
    deposit_amount = float(payload.get("deposit_amount", 0) or 0)
    content = {
        "employees": employees,
        "cash_drawer": cash_drawer,
        "deductions": deductions,
        "deposit_amount": deposit_amount,
        "drawer_total": cash_drawer["drawer_total"],
    }

    existing = get_db().execute(
        """SELECT id FROM daily_logs
           WHERE company_id = ? AND location_id = ? AND log_date = ?""",
        (company_id, location_id, log_date),
        fetch=True,
    )
    if existing:
        get_db().execute(
            """UPDATE daily_logs
               SET shift = ?, sales_by_category = ?, total_sales = ?, notes = ?, updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (
                payload.get("shift", "Day"),
                safe_dumps_json(content),
                total_sales,
                payload.get("notes", ""),
                existing["id"],
            ),
        )
        return {"ok": True, "daily_log_id": existing["id"], "updated": True}

    log_id = generate_id()
    get_db().execute(
        """INSERT INTO daily_logs
           (id, company_id, location_id, log_date, shift, sales_by_category, total_sales, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            log_id,
            company_id,
            location_id,
            log_date,
            payload.get("shift", "Day"),
            safe_dumps_json(content),
            total_sales,
            payload.get("notes", ""),
        ),
    )
    return {"ok": True, "daily_log_id": log_id, "updated": False}


def load_cash_drawer(company_id: str, entry_date: str, shift: str = "Day", location_id: Optional[str] = None) -> Dict[str, Any]:
    if location_id:
        row = get_db().execute(
            """SELECT * FROM cash_entries
               WHERE company_id = ? AND location_id = ? AND entry_date = ? AND shift = ? AND notes = 'drawer'
               ORDER BY updated_at DESC, created_at DESC
               LIMIT 1""",
            (company_id, location_id, entry_date, shift),
            fetch=True,
        )
    else:
        row = get_db().execute(
            """SELECT * FROM cash_entries
               WHERE company_id = ? AND entry_date = ? AND shift = ? AND notes = 'drawer'
               ORDER BY updated_at DESC, created_at DESC
               LIMIT 1""",
            (company_id, entry_date, shift),
            fetch=True,
        )

    if not row:
        return {
            "shift": shift,
            "pennies": 0,
            "nickels": 0,
            "dimes": 0,
            "quarters": 0,
            "ones": 0,
            "fives": 0,
            "tens": 0,
            "twenties": 0,
            "fifties": 0,
            "hundreds": 0,
            "total": 0,
        }

    data = dict(row)
    coins = safe_loads_json(data.get("coins"), default={}) or {}
    bills = safe_loads_json(data.get("bills"), default={}) or {}
    return {
        "id": data["id"],
        "shift": data.get("shift") or shift,
        "pennies": float(coins.get("pennies", 0) or 0),
        "nickels": float(coins.get("nickels", 0) or 0),
        "dimes": float(coins.get("dimes", 0) or 0),
        "quarters": float(coins.get("quarters", 0) or 0),
        "ones": float(bills.get("ones", 0) or 0),
        "fives": float(bills.get("fives", 0) or 0),
        "tens": float(bills.get("tens", 0) or 0),
        "twenties": float(bills.get("twenties", 0) or 0),
        "fifties": float(bills.get("fifties", 0) or 0),
        "hundreds": float(bills.get("hundreds", 0) or 0),
        "total": float(data.get("total_cash") or 0),
    }


def save_cash_drawer(company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    entry_date = payload.get("date") or payload.get("entry_date")
    shift = payload.get("shift") or "Day"
    location_id = payload.get("location_id")
    if not entry_date:
        return {"ok": False, "error": "date is required"}

    coins = {
        "pennies": float(payload.get("pennies", 0) or 0),
        "nickels": float(payload.get("nickels", 0) or 0),
        "dimes": float(payload.get("dimes", 0) or 0),
        "quarters": float(payload.get("quarters", 0) or 0),
    }
    bills = {
        "ones": float(payload.get("ones", 0) or 0),
        "fives": float(payload.get("fives", 0) or 0),
        "tens": float(payload.get("tens", 0) or 0),
        "twenties": float(payload.get("twenties", 0) or 0),
        "fifties": float(payload.get("fifties", 0) or 0),
        "hundreds": float(payload.get("hundreds", 0) or 0),
    }
    total = float(payload.get("total", 0) or 0)

    if location_id:
        existing = get_db().execute(
            """SELECT id FROM cash_entries
               WHERE company_id = ? AND location_id = ? AND entry_date = ? AND shift = ? AND notes = 'drawer'""",
            (company_id, location_id, entry_date, shift),
            fetch=True,
        )
    else:
        existing = get_db().execute(
            """SELECT id FROM cash_entries
               WHERE company_id = ? AND entry_date = ? AND shift = ? AND notes = 'drawer'""",
            (company_id, entry_date, shift),
            fetch=True,
        )

    if existing:
        get_db().execute(
            """UPDATE cash_entries
               SET coins = ?, bills = ?, total_cash = ?, updated_at = CURRENT_TIMESTAMP
               WHERE id = ?""",
            (safe_dumps_json(coins), safe_dumps_json(bills), total, existing["id"]),
        )
        return {"ok": True, "cash_entry_id": existing["id"], "updated": True}

    entry_id = generate_id()
    get_db().execute(
        """INSERT INTO cash_entries
           (id, company_id, location_id, entry_date, shift, coins, bills, credit_cards, total_cash, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            entry_id,
            company_id,
            location_id,
            entry_date,
            shift,
            safe_dumps_json(coins),
            safe_dumps_json(bills),
            safe_dumps_json({}),
            total,
            "drawer",
        ),
    )
    return {"ok": True, "cash_entry_id": entry_id, "updated": False}


def list_cash_deductions(company_id: str, entry_date: str, location_id: Optional[str] = None) -> List[Dict[str, Any]]:
    if location_id:
        rows = get_db().execute(
            """SELECT id, total_cash, notes
               FROM cash_entries
               WHERE company_id = ? AND location_id = ? AND entry_date = ? AND shift = 'Deduction'
               ORDER BY created_at DESC""",
            (company_id, location_id, entry_date),
            fetch="all",
        )
    else:
        rows = get_db().execute(
            """SELECT id, total_cash, notes
               FROM cash_entries
               WHERE company_id = ? AND entry_date = ? AND shift = 'Deduction'
               ORDER BY created_at DESC""",
            (company_id, entry_date),
            fetch="all",
        )

    deductions = []
    for row in rows or []:
        data = dict(row)
        deductions.append(
            {
                "id": data["id"],
                "description": data.get("notes") or "Deduction",
                "amount": float(data.get("total_cash") or 0),
            }
        )
    return deductions


def save_cash_deduction(company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    entry_date = payload.get("date") or payload.get("entry_date")
    description = str(payload.get("description") or "").strip()
    amount = float(payload.get("amount", 0) or 0)
    location_id = payload.get("location_id")
    if not entry_date:
        return {"ok": False, "error": "date is required"}
    if not description:
        return {"ok": False, "error": "description is required"}

    deduction_id = generate_id()
    get_db().execute(
        """INSERT INTO cash_entries
           (id, company_id, location_id, entry_date, shift, coins, bills, credit_cards, total_cash, notes)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            deduction_id,
            company_id,
            location_id,
            entry_date,
            "Deduction",
            safe_dumps_json({}),
            safe_dumps_json({}),
            safe_dumps_json({}),
            amount,
            description,
        ),
    )
    return {"ok": True, "deduction_id": deduction_id}


def delete_cash_deduction(company_id: str, deduction_id: str) -> Dict[str, Any]:
    changed = get_db().execute(
        """DELETE FROM cash_entries
           WHERE id = ? AND company_id = ? AND shift = 'Deduction'""",
        (deduction_id, company_id),
    )
    if changed < 1:
        return {"ok": False, "error": "Deduction not found"}
    return {"ok": True}


def create_daily_log(company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not payload.get("log_date"):
        return {"ok": False, "error": "log_date is required"}
    log_id = DailyLog.create(company_id, payload)
    return {"ok": True, "daily_log_id": log_id}


def create_cash_entry(company_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    if not payload.get("entry_date"):
        return {"ok": False, "error": "entry_date is required"}
    entry_id = CashEntry.create(company_id, payload)
    return {"ok": True, "cash_entry_id": entry_id}
