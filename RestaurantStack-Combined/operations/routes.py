"""Routes for operations module."""

import json
from datetime import datetime

from flask import Blueprint, jsonify, request, render_template, session, redirect, url_for, flash
from core.security import require_login, require_company_access, log_action
from operations.logic import (
    list_employees,
    list_locations,
    list_employee_records,
    add_employee,
    add_employee_record,
    remove_employee_record,
    restore_employee_record,
    import_employee_records,
    get_dashboard_data,
    get_available_log_dates,
    get_employee_name_options,
    get_daily_summary_report,
    get_employee_performance_report,
    get_cash_deductions_report,
    load_daily_log,
    save_daily_log,
    load_cash_drawer,
    save_cash_drawer,
    list_cash_deductions,
    save_cash_deduction,
    delete_cash_deduction,
    create_daily_log,
    create_cash_entry,
)

operations_bp = Blueprint("operations", __name__, url_prefix="/operations")


@operations_bp.route("/", methods=["GET"])
@require_login
@require_company_access
def operations_home():
    company_id = session.get("company_id")
    dashboard = get_dashboard_data(company_id)
    return render_template("operations/home.html", **dashboard)


@operations_bp.route("/dashboard", methods=["GET"])
@require_login
@require_company_access
def operations_dashboard():
    return redirect(url_for("operations.operations_home"))


@operations_bp.route("/daily-log", methods=["GET", "POST"])
@require_login
@require_company_access
def operations_daily_log():
    company_id = session.get("company_id")
    locations = list_locations(company_id)
    selected_date = request.args.get("date", datetime.now().strftime("%Y-%m-%d"))
    selected_location = request.args.get("location_id") or session.get("selected_location_id")

    if not selected_location and locations:
        selected_location = locations[0]["id"]

    if selected_location:
        session["selected_location_id"] = selected_location

    if request.method == "POST":
        employee_data_json = request.form.get("employee_data", "[]")
        try:
            employees = json.loads(employee_data_json) if employee_data_json else []
        except json.JSONDecodeError:
            employees = []

        payload = {
            "date": request.form.get("date"),
            "location_id": request.form.get("location_id") or selected_location,
            "shift": request.form.get("shift", "Day"),
            "notes": request.form.get("notes", ""),
            "employees": employees,
            "pennies": request.form.get("pennies", 0),
            "nickels": request.form.get("nickels", 0),
            "dimes": request.form.get("dimes", 0),
            "quarters": request.form.get("quarters", 0),
            "ones": request.form.get("ones", 0),
            "fives": request.form.get("fives", 0),
            "tens": request.form.get("tens", 0),
            "twenties": request.form.get("twenties", 0),
            "fifties": request.form.get("fifties", 0),
            "hundreds": request.form.get("hundreds", 0),
            "drawer_total": request.form.get("drawer_total", 0),
            "deposit_amount": request.form.get("deposit_amount", 0),
            "deduction_descs": request.form.getlist("deduction_desc"),
            "deduction_locations": request.form.getlist("deduction_location"),
            "deduction_amounts": request.form.getlist("deduction_amount"),
        }
        result = save_daily_log(company_id, payload)
        if result["ok"]:
            log_action(
                "daily_log_saved",
                f"date={payload['date']}; location_id={payload['location_id']}; employees={len(employees)}",
            )
            flash("Daily log saved.", "success")
            return redirect(
                url_for(
                    "operations.operations_daily_log",
                    date=payload["date"],
                    location_id=payload["location_id"],
                )
            )
        flash(result["error"], "danger")

    log_data = load_daily_log(company_id, selected_date, selected_location)
    employee_names = get_employee_name_options(company_id)
    return render_template(
        "operations/daily_log.html",
        date=selected_date,
        log_data=log_data,
        locations=locations,
        selected_location_id=selected_location,
        employee_names=employee_names,
    )


@operations_bp.route("/cash-manager", methods=["GET", "POST"])
@require_login
@require_company_access
def operations_cash_manager():
    company_id = session.get("company_id")
    selected_date = request.args.get("date", datetime.now().strftime("%Y-%m-%d"))
    active_tab = request.args.get("tab", "drawer")
    locations = list_locations(company_id)
    selected_location = request.args.get("location_id") or session.get("selected_location_id")

    if not selected_location and locations:
        selected_location = locations[0]["id"]
    if selected_location:
        session["selected_location_id"] = selected_location

    if request.method == "POST":
        action = request.form.get("action")
        if action == "save_drawer":
            payload = {
                "date": request.form.get("date"),
                "location_id": request.form.get("location_id") or selected_location,
                "shift": request.form.get("shift", "Day"),
                "pennies": request.form.get("pennies", 0),
                "nickels": request.form.get("nickels", 0),
                "dimes": request.form.get("dimes", 0),
                "quarters": request.form.get("quarters", 0),
                "ones": request.form.get("ones", 0),
                "fives": request.form.get("fives", 0),
                "tens": request.form.get("tens", 0),
                "twenties": request.form.get("twenties", 0),
                "fifties": request.form.get("fifties", 0),
                "hundreds": request.form.get("hundreds", 0),
                "total": request.form.get("total", 0),
            }
            result = save_cash_drawer(company_id, payload)
            if result["ok"]:
                log_action("cash_manager_save_drawer", f"date={payload['date']}; shift={payload['shift']}")
                flash("Cash drawer saved successfully.", "success")
            else:
                flash(result["error"], "danger")
        elif action == "save_deduction":
            payload = {
                "date": request.form.get("date"),
                "location_id": request.form.get("location_id") or selected_location,
                "description": request.form.get("description"),
                "amount": request.form.get("amount", 0),
            }
            result = save_cash_deduction(company_id, payload)
            if result["ok"]:
                log_action("cash_manager_save_deduction", f"date={payload['date']}; deduction_id={result['deduction_id']}")
                flash("Deduction saved successfully.", "success")
            else:
                flash(result["error"], "danger")
        elif action == "delete_deduction":
            deduction_id = request.form.get("deduction_id")
            result = delete_cash_deduction(company_id, deduction_id)
            if result["ok"]:
                log_action("cash_manager_delete_deduction", f"deduction_id={deduction_id}")
                flash("Deduction deleted successfully.", "success")
            else:
                flash(result["error"], "danger")

        redirect_date = request.form.get("date", selected_date)
        redirect_location = request.form.get("location_id") or selected_location
        return redirect(
            url_for(
                "operations.operations_cash_manager",
                date=redirect_date,
                tab=active_tab,
                location_id=redirect_location,
            )
        )

    drawer_data = load_cash_drawer(company_id, selected_date, "Day", selected_location)
    deductions = list_cash_deductions(company_id, selected_date, selected_location)
    return render_template(
        "operations/cash_manager.html",
        date=selected_date,
        active_tab=active_tab,
        drawer_data=drawer_data,
        deductions=deductions,
        locations=locations,
        selected_location_id=selected_location,
    )


@operations_bp.route("/employees", methods=["GET"])
@require_login
@require_company_access
def operations_employees():
    company_id = session.get("company_id")
    locations = list_locations(company_id)
    selected_location = request.args.get("location_id") or session.get("selected_location_id")
    if not selected_location and locations:
        selected_location = locations[0]["id"]
    if selected_location:
        session["selected_location_id"] = selected_location
    return render_template(
        "operations/employees.html",
        locations=locations,
        selected_location_id=selected_location,
    )


@operations_bp.route("/reports", methods=["GET"])
@require_login
@require_company_access
def operations_reports():
    company_id = session.get("company_id")
    locations = list_locations(company_id)
    selected_location = request.args.get("location_id") or session.get("selected_location_id")
    if not selected_location and locations:
        selected_location = locations[0]["id"]
    if selected_location:
        session["selected_location_id"] = selected_location
    available_dates = get_available_log_dates(company_id, selected_location)
    return render_template(
        "operations/reports.html",
        locations=locations,
        selected_location_id=selected_location,
        available_dates=available_dates,
    )


@operations_bp.route("/api/employee-names", methods=["GET"])
@require_login
@require_company_access
def employee_names():
    company_id = session.get("company_id")
    return jsonify({"employee_names": get_employee_name_options(company_id)})


@operations_bp.route("/api/employees/roster", methods=["GET"])
@require_login
@require_company_access
def get_employee_roster():
    company_id = session.get("company_id")
    include_inactive = request.args.get("include_inactive", "1") == "1"
    location_id = request.args.get("location_id") or session.get("selected_location_id")
    rows = list_employee_records(company_id, location_id, include_inactive)
    active = [row for row in rows if int(row.get("is_active") or 0) == 1]
    removed = [row for row in rows if int(row.get("is_active") or 0) == 0]
    return jsonify({"success": True, "employees": active, "removed_employees": removed})


@operations_bp.route("/api/employees/add", methods=["POST"])
@require_login
@require_company_access
def add_employee_roster_item():
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or request.form.to_dict()
    payload["location_id"] = payload.get("location_id") or session.get("selected_location_id")
    result = add_employee_record(company_id, payload)
    if not result["ok"]:
        return jsonify(result), 400
    log_action("employee_added", f"employee_id={result['employee_id']}")
    return jsonify(result), 201


@operations_bp.route("/api/employees/import", methods=["POST"])
@require_login
@require_company_access
def import_employees_file():
    company_id = session.get("company_id")
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"ok": False, "error": "No file uploaded"}), 400
    location_id = request.form.get("location_id") or session.get("selected_location_id")
    result = import_employee_records(company_id, location_id, upload.filename or "", upload.read())
    if not result["ok"]:
        return jsonify(result), 400
    log_action("employees_imported", f"rows={result['rows']}; added={result['added']}; skipped={result['skipped']}")
    return jsonify(result), 200


@operations_bp.route("/api/employees/<employee_id>/remove", methods=["POST"])
@require_login
@require_company_access
def remove_employee(employee_id: str):
    company_id = session.get("company_id")
    result = remove_employee_record(company_id, employee_id)
    if not result["ok"]:
        return jsonify(result), 404
    log_action("employee_removed", f"employee_id={employee_id}")
    return jsonify(result), 200


@operations_bp.route("/api/employees/<employee_id>/restore", methods=["POST"])
@require_login
@require_company_access
def restore_employee(employee_id: str):
    company_id = session.get("company_id")
    result = restore_employee_record(company_id, employee_id)
    if not result["ok"]:
        return jsonify(result), 404
    log_action("employee_restored", f"employee_id={employee_id}")
    return jsonify(result), 200


@operations_bp.route("/api/reports/daily-summary", methods=["GET"])
@require_login
@require_company_access
def operations_report_daily_summary():
    company_id = session.get("company_id")
    location_id = request.args.get("location_id") or session.get("selected_location_id")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    shift_filter = request.args.get("shift_filter", "Full")
    data = get_daily_summary_report(company_id, location_id, start_date, end_date, shift_filter)
    return jsonify({"success": True, "data": data})


@operations_bp.route("/api/reports/employee-performance", methods=["GET"])
@require_login
@require_company_access
def operations_report_employee_performance():
    company_id = session.get("company_id")
    location_id = request.args.get("location_id") or session.get("selected_location_id")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    shift_filter = request.args.get("shift_filter", "Full")
    employee_name = request.args.get("employee_name", "")
    data = get_employee_performance_report(
        company_id,
        location_id,
        start_date,
        end_date,
        shift_filter,
        employee_name,
    )
    return jsonify({"success": True, "data": data})


@operations_bp.route("/api/reports/cash-deductions", methods=["GET"])
@require_login
@require_company_access
def operations_report_cash_deductions():
    company_id = session.get("company_id")
    location_id = request.args.get("location_id") or session.get("selected_location_id")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    data = get_cash_deductions_report(company_id, location_id, start_date, end_date)
    return jsonify({"success": True, **data})


@operations_bp.route("/api/employees", methods=["GET"])
@require_login
@require_company_access
def get_employees():
    company_id = session.get("company_id")
    return jsonify({"employees": list_employees(company_id)})


@operations_bp.route("/api/employees", methods=["POST"])
@require_login
@require_company_access
def post_employee():
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or request.form.to_dict()
    result = add_employee(company_id, payload)
    if not result["ok"]:
        return jsonify(result), 400
    log_action("create_employee", f"employee_id={result['employee_id']}")
    return jsonify(result), 201


@operations_bp.route("/api/daily-logs", methods=["POST"])
@require_login
@require_company_access
def post_daily_log():
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or request.form.to_dict()
    result = create_daily_log(company_id, payload)
    if not result["ok"]:
        return jsonify(result), 400
    log_action("create_daily_log", f"daily_log_id={result['daily_log_id']}")
    return jsonify(result), 201


@operations_bp.route("/api/cash-entries", methods=["POST"])
@require_login
@require_company_access
def post_cash_entry():
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or request.form.to_dict()
    result = create_cash_entry(company_id, payload)
    if not result["ok"]:
        return jsonify(result), 400
    log_action("create_cash_entry", f"cash_entry_id={result['cash_entry_id']}")
    return jsonify(result), 201
