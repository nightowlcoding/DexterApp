"""Routes for admin module."""

from flask import Blueprint, jsonify, request, render_template, session
from core.security import require_login, require_role, require_company_access, log_action
from core.database import get_db
from auth.logic import create_company

admin_bp = Blueprint("admin", __name__, url_prefix="/admin")


@admin_bp.route("/", methods=["GET"])
@require_login
@require_role(["business_admin", "manager"])
def admin_home():
    return render_template("admin/home.html")


@admin_bp.route("/api/companies", methods=["GET"])
@require_login
def get_companies():
    user_id = session.get("user_id")
    rows = get_db().execute(
        """SELECT c.id, c.name, c.address, uc.role
           FROM companies c
           JOIN user_companies uc ON uc.company_id = c.id
           WHERE uc.user_id = ?
           ORDER BY c.name""",
        (user_id,),
        fetch="all",
    )
    companies = [dict(r) for r in rows] if rows else []
    return jsonify({"companies": companies})


@admin_bp.route("/api/companies", methods=["POST"])
@require_login
def post_company():
    user_id = session.get("user_id")
    payload = request.get_json(silent=True) or request.form.to_dict()
    success, message, company_id = create_company(
        payload.get("name", ""),
        user_id,
        payload.get("address", ""),
        payload.get("phone", ""),
        payload.get("email", ""),
    )
    if not success:
        return jsonify({"ok": False, "error": message}), 400
    log_action("create_company", f"company_id={company_id}", company_id=company_id, user_id=user_id)
    return jsonify({"ok": True, "company_id": company_id}), 201


@admin_bp.route("/api/users", methods=["GET"])
@require_login
@require_company_access
def get_company_users():
    company_id = session.get("company_id")
    rows = get_db().execute(
        """SELECT u.id, u.username, u.email, uc.role
           FROM users u
           JOIN user_companies uc ON uc.user_id = u.id
           WHERE uc.company_id = ?
           ORDER BY u.username""",
        (company_id,),
        fetch="all",
    )
    users = [dict(r) for r in rows] if rows else []
    return jsonify({"users": users})


@admin_bp.route("/api/locations", methods=["GET"])
@require_login
@require_company_access
def get_locations():
    company_id = session.get("company_id")
    rows = get_db().execute(
        """SELECT id, name, address, phone, is_active
           FROM locations
           WHERE company_id = ?
           ORDER BY name""",
        (company_id,),
        fetch="all",
    )
    locations = [dict(r) for r in rows] if rows else []
    return jsonify({"locations": locations})


@admin_bp.route("/api/locations", methods=["POST"])
@require_login
@require_role(["business_admin", "manager"])
@require_company_access
def post_location():
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or request.form.to_dict()
    if not payload.get("name"):
        return jsonify({"ok": False, "error": "Location name is required"}), 400

    from core.utils import generate_id

    location_id = generate_id()
    get_db().execute(
        """INSERT INTO locations (id, company_id, name, address, phone, manager_user_id)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            location_id,
            company_id,
            payload.get("name"),
            payload.get("address", ""),
            payload.get("phone", ""),
            payload.get("manager_user_id"),
        ),
    )
    log_action("create_location", f"location_id={location_id}")
    return jsonify({"ok": True, "location_id": location_id}), 201
