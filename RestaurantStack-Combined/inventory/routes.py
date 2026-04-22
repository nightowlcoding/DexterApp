"""Routes for inventory module."""

from flask import Blueprint, jsonify, request, render_template, session
from core.security import require_login, require_company_access, log_action
from inventory.logic import (
    get_inventory_dashboard,
    get_inventory_snapshot,
    list_inventory_snapshots,
    save_inventory_snapshot,
    delete_inventory_snapshot,
    upload_inventory_csv,
    upload_products_csv,
    upload_orders_csv,
    list_products,
    create_product,
    update_product,
    list_orders,
    create_order,
)

inventory_bp = Blueprint("inventory", __name__, url_prefix="/inventory")


@inventory_bp.route("/", methods=["GET"])
@require_login
@require_company_access
def inventory_home():
    company_id = session.get("company_id")
    dashboard = get_inventory_dashboard(company_id)
    return render_template("inventory/home.html", **dashboard)


@inventory_bp.route("/api/inventory/<location_id>/<snapshot_date>", methods=["GET"])
@require_login
@require_company_access
def get_inventory_snapshot_rows(location_id: str, snapshot_date: str):
    company_id = session.get("company_id")
    rows = get_inventory_snapshot(company_id, location_id, snapshot_date)
    return jsonify({"rows": rows})


@inventory_bp.route("/api/inventory/save", methods=["POST"])
@require_login
@require_company_access
def save_inventory_endpoint():
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or {}
    result = save_inventory_snapshot(
        company_id,
        payload.get("location_id") or payload.get("location"),
        payload.get("snapshot_date") or payload.get("date"),
        payload.get("inventory") or {},
        source="manual",
    )
    if not result["ok"]:
        return jsonify(result), 400
    log_action("inventory_snapshot_saved", f"date={payload.get('snapshot_date') or payload.get('date')}")
    return jsonify(result), 200


@inventory_bp.route("/api/inventory/list", methods=["GET"])
@require_login
@require_company_access
def list_inventory_endpoint():
    company_id = session.get("company_id")
    location_id = request.args.get("location_id")
    rows = list_inventory_snapshots(company_id, location_id)
    return jsonify({"success": True, "items": rows})


@inventory_bp.route("/api/inventory/delete", methods=["POST"])
@require_login
@require_company_access
def delete_inventory_endpoint():
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or {}
    result = delete_inventory_snapshot(
        company_id,
        payload.get("location_id") or payload.get("location"),
        payload.get("snapshot_date") or payload.get("date"),
    )
    if not result["ok"]:
        return jsonify(result), 404
    log_action("inventory_snapshot_deleted", f"date={payload.get('snapshot_date') or payload.get('date')}")
    return jsonify(result), 200


@inventory_bp.route("/api/inventory/upload", methods=["POST"])
@require_login
@require_company_access
def upload_inventory_endpoint():
    company_id = session.get("company_id")
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"ok": False, "error": "No file uploaded"}), 400
    location_id = request.form.get("location_id") or request.form.get("location")
    default_date = request.form.get("inventory_date") or request.form.get("snapshot_date")
    result = upload_inventory_csv(company_id, location_id, upload.filename or "", upload.read(), default_date)
    if not result["ok"]:
        return jsonify(result), 400
    log_action("inventory_uploaded", f"dates={result.get('saved_dates_count', 0)}")
    return jsonify(result), 200


@inventory_bp.route("/api/products/upload", methods=["POST"])
@require_login
@require_company_access
def upload_products_endpoint():
    company_id = session.get("company_id")
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"ok": False, "error": "No file uploaded"}), 400
    result = upload_products_csv(company_id, upload.filename or "", upload.read())
    if not result["ok"]:
        return jsonify(result), 400
    log_action("products_uploaded", f"added={result.get('added', 0)}; updated={result.get('updated', 0)}")
    return jsonify(result), 200


@inventory_bp.route("/api/orders/upload", methods=["POST"])
@require_login
@require_company_access
def upload_orders_endpoint():
    company_id = session.get("company_id")
    upload = request.files.get("file")
    if upload is None:
        return jsonify({"ok": False, "error": "No file uploaded"}), 400
    location_id = request.form.get("location_id") or request.form.get("location")
    order_date = request.form.get("order_date")
    result = upload_orders_csv(company_id, location_id, upload.filename or "", upload.read(), order_date)
    if not result["ok"]:
        return jsonify(result), 400
    log_action("orders_uploaded", f"rows={result.get('saved_rows', 0)}")
    return jsonify(result), 200


@inventory_bp.route("/api/products", methods=["GET"])
@require_login
@require_company_access
def get_products():
    company_id = session.get("company_id")
    return jsonify({"products": list_products(company_id)})


@inventory_bp.route("/api/products", methods=["POST"])
@require_login
@require_company_access
def post_product():
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or request.form.to_dict()
    result = create_product(company_id, payload)
    if not result["ok"]:
        return jsonify(result), 400
    log_action("create_product", f"product_id={result['product_id']}")
    return jsonify(result), 201


@inventory_bp.route("/api/products/<product_id>", methods=["PUT"])
@require_login
@require_company_access
def put_product(product_id: str):
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or {}
    result = update_product(company_id, product_id, payload)
    if not result["ok"]:
        return jsonify(result), 404
    log_action("update_product", f"product_id={product_id}")
    return jsonify(result), 200


@inventory_bp.route("/api/orders", methods=["GET"])
@require_login
@require_company_access
def get_orders():
    company_id = session.get("company_id")
    return jsonify({"orders": list_orders(company_id)})


@inventory_bp.route("/api/orders", methods=["POST"])
@require_login
@require_company_access
def post_order():
    company_id = session.get("company_id")
    payload = request.get_json(silent=True) or request.form.to_dict()
    result = create_order(company_id, payload)
    log_action("create_order", f"order_id={result['order_id']}")
    return jsonify(result), 201
