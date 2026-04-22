"""
Full smoke-test suite for RestaurantStack-Combined.
Starts the Flask test client, creates a test user, logs in,
and hits every route checking for 200/302/expected JSON.
"""

import sys
import io
import json
import os
import traceback
from datetime import date as _date, datetime

# Force UTF-8 stdout on Windows to handle box-drawing chars
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# ── Bootstrap the app ──────────────────────────────────────────────────────────
sys.path.insert(0, r'c:\Users\arnol\OneDrive\Desktop\AIO-Python\RestaurantStack-Combined')
from app import create_app
from core.database import get_db

app = create_app()
app.config['TESTING'] = True
app.config['WTF_CSRF_ENABLED'] = False

TODAY = _date.today().isoformat()
PASS = '\033[92mPASS\033[0m'
FAIL = '\033[91mFAIL\033[0m'
WARN = '\033[93mWARN\033[0m'
results = []

REPORT_DIR = os.path.join(os.path.dirname(__file__), 'smoke_reports')
RUN_TS = datetime.now().strftime('%Y%m%d_%H%M%S')
REPORT_PATH = os.path.join(REPORT_DIR, f'smoke_full_{RUN_TS}.json')
LATEST_REPORT_PATH = os.path.join(REPORT_DIR, 'smoke_full_latest.json')

def check(label, resp, ok_codes=(200,), json_key=None):
    status = resp.status_code
    ok = status in ok_codes
    body = ''
    try:
        j = resp.get_json(force=True, silent=True) or {}
        body = json.dumps(j)[:120]
        if json_key and json_key not in j:
            ok = False
            body += f'  << missing key "{json_key}"'
    except Exception:
        body = resp.data[:120].decode(errors='replace')
    icon = PASS if ok else FAIL
    results.append((ok, label, status, body))
    print(f'  {icon}  [{status}]  {label}')
    if not ok:
        print(f'         body: {body}')
    return resp

# ── Seed helpers ───────────────────────────────────────────────────────────────
def seed_user_and_company(client):
    """Register + login, return (company_id, location_id)."""
    with app.app_context():
        db = get_db()
        # Clean slate — delete in FK-safe order
        user = db.execute("SELECT id FROM users WHERE username='smoke_user'", fetch=True)
        co   = db.execute("SELECT id FROM companies WHERE name='SmokeTestCo'", fetch=True)
        uid  = user['id'] if user else None
        cid  = co['id']   if co   else None
        if cid:
            for tbl in ('order_invoices', 'daily_logs', 'cash_entries', 'inventory',
                        'inventory_snapshots', 'order_snapshots', 'invoice_imports',
                        'orders', 'employees', 'products',
                        'audit_log', 'sessions', 'user_companies', 'locations'):
                db.execute(f"DELETE FROM {tbl} WHERE company_id=?", (cid,))
        if uid:
            for tbl in ('audit_log', 'sessions', 'user_companies'):
                db.execute(f"DELETE FROM {tbl} WHERE user_id=?", (uid,))
            db.execute("DELETE FROM users WHERE id=?", (uid,))
        if cid:
            db.execute("DELETE FROM companies WHERE id=?", (cid,))

    # Register (field names must match auth/routes.py)
    r = client.post('/auth/register', data={
        'username': 'smoke_user',
        'password': 'Smoke1234!',
        'password_confirm': 'Smoke1234!',
        'email': 'smoke@test.com',
        'company_name': 'SmokeTestCo',
    }, follow_redirects=True)
    check('POST /auth/register', r, ok_codes=(200,))

    # Login
    r = client.post('/auth/login', data={
        'username': 'smoke_user',
        'password': 'Smoke1234!'
    }, follow_redirects=True)
    check('POST /auth/login', r, ok_codes=(200,))

    # Get company_id + location_id from DB using fetch= parameter
    with app.app_context():
        db = get_db()
        co  = db.execute("SELECT id FROM companies WHERE name='SmokeTestCo'", fetch=True)
        company_id = co['id'] if co else None
        loc = db.execute("SELECT id FROM locations WHERE company_id=?", (company_id,), fetch=True) if company_id else None
        loc_id = loc['id'] if loc else None

    # Select company via POST
    if company_id:
        r = client.post('/auth/select-company', data={
            'company_id': company_id,
            'role': 'owner'
        }, follow_redirects=True)
        check('POST /auth/select-company', r, ok_codes=(200,))

    return company_id, loc_id


# ═══════════════════════════════════════════════════════════════════════════════
with app.test_client() as client:

    print('\n══════════════════════════════════════════')
    print(' RestaurantStack Smoke Test')
    print('══════════════════════════════════════════\n')

    # ── Setup ──────────────────────────────────────────────────────────────────
    print('── Setup ─────────────────────')
    company_id, loc_id = seed_user_and_company(client)
    print(f'   company_id={company_id}, loc_id={loc_id}\n')

    # ── Auth / Health ──────────────────────────────────────────────────────────
    print('── Auth / Health ─────────────')
    check('GET /health',       client.get('/health'),       ok_codes=(200,), json_key='status')
    check('GET /auth/health',  client.get('/auth/health'),  ok_codes=(200,))
    check('GET / (index)',     client.get('/'),              ok_codes=(200,))

    # ── Operations pages ──────────────────────────────────────────────────────
    print('\n── Operations (page renders) ─')
    check('GET /operations/',             client.get('/operations/'),                       ok_codes=(200,))
    check('GET /operations/dashboard (redirects to home)', client.get('/operations/dashboard'), ok_codes=(200, 302))
    check('GET /operations/daily-log',    client.get(f'/operations/daily-log?date={TODAY}'), ok_codes=(200,))
    check('GET /operations/cash-manager', client.get(f'/operations/cash-manager?date={TODAY}'), ok_codes=(200,))
    check('GET /operations/employees',    client.get('/operations/employees'),              ok_codes=(200,))
    check('GET /operations/reports',      client.get('/operations/reports'),                ok_codes=(200,))

    # ── Operations APIs ───────────────────────────────────────────────────────
    print('\n── Operations APIs ───────────')
    check('GET /operations/api/employee-names', client.get('/operations/api/employee-names'), ok_codes=(200,))
    check('GET /operations/api/employees',      client.get('/operations/api/employees'),       ok_codes=(200,))
    check('GET /operations/api/employees/roster', client.get('/operations/api/employees/roster'), ok_codes=(200,))

    # Add an employee
    r = check('POST /operations/api/employees/add',
        client.post('/operations/api/employees/add',
            json={'first_name': 'John', 'last_name': 'Smoke', 'location_id': loc_id}),
        ok_codes=(200, 201))
    emp_id = None
    try:
        emp_id = r.get_json(force=True, silent=True).get('id') or r.get_json(force=True, silent=True).get('employee_id')
    except Exception:
        pass

    check('GET /operations/api/reports/daily-summary',
        client.get(f'/operations/api/reports/daily-summary?location_id={loc_id}&start_date=2025-01-01&end_date={TODAY}'),
        ok_codes=(200,))
    check('GET /operations/api/reports/employee-performance',
        client.get(f'/operations/api/reports/employee-performance?location_id={loc_id}&start_date=2025-01-01&end_date={TODAY}'),
        ok_codes=(200,))
    check('GET /operations/api/reports/cash-deductions',
        client.get(f'/operations/api/reports/cash-deductions?location_id={loc_id}&start_date=2025-01-01&end_date={TODAY}'),
        ok_codes=(200,))

    # POST daily log
    check('POST /operations/api/daily-logs',

            client.post('/operations/api/daily-logs',
                json={'log_date': TODAY, 'location_id': loc_id, 'notes': 'smoke test',
                      'shift': 'Day', 'employee_id': None,
                      'sales_by_category': {}, 'total_sales': 0}),
            ok_codes=(200, 201))

    # POST cash entry
    check('POST /operations/api/cash-entries',
        client.post('/operations/api/cash-entries',
            json={'entry_date': TODAY, 'location_id': loc_id, 'shift': 'Day',
                'coins': 5.00, 'bills': 57.00, 'credit_cards': 0,
                'total_cash': 62.00, 'notes': 'smoke'}),
        ok_codes=(200, 201))
    # Create a location so inventory snapshot tests have a loc_id
    print('\n-- Create test location ---------------')
    r2 = client.post('/admin/api/locations',
        json={'name': 'Smoke Bar', 'address': '1 Test St', 'phone': '555-0001'}) 
    if r2.status_code in (200, 201):
        j2 = r2.get_json(force=True, silent=True) or {}
        loc_id = j2.get('id') or j2.get('location_id') or loc_id
    check('POST /admin/api/locations (for inv tests)', r2, ok_codes=(200, 201))
    print(f'   loc_id after create={loc_id}')

    # ── Inventory pages ───────────────────────────────────────────────────────
    print('\n── Inventory (page renders) ──')
    check('GET /inventory/', client.get('/inventory/'), ok_codes=(200,))

    # ── Inventory APIs ────────────────────────────────────────────────────────
    print('\n── Inventory APIs ────────────')
    check('GET /inventory/api/products',
        client.get('/inventory/api/products'),
        ok_codes=(200,))

    # Add a product
    r = check('POST /inventory/api/products',
        client.post('/inventory/api/products',
            json={'name': 'Smoke Beer', 'product_number': 'SMOK001', 'brand': 'SmokeBrewery',
                  'package_size': '24x12oz', 'group_name': 'Beer', 'unit_cost': 18.50}),
        ok_codes=(200, 201))
    prod_id = None
    try:
        prod_id = r.get_json(force=True, silent=True).get('id') or r.get_json(force=True, silent=True).get('product_id')
    except Exception:
        pass

    check('GET /inventory/api/orders',
        client.get('/inventory/api/orders'),
        ok_codes=(200,))

    if loc_id:
        check('GET /inventory/api/inventory/list',
            client.get(f'/inventory/api/inventory/list?location_id={loc_id}'),
            ok_codes=(200,))

        check('POST /inventory/api/inventory/save',
            client.post('/inventory/api/inventory/save',
                json={'location_id': loc_id, 'snapshot_date': TODAY,
                      'inventory': {'SMOK001': 12}}),
            ok_codes=(200, 201))

        check(f'GET /inventory/api/inventory/{loc_id}/{TODAY}',
            client.get(f'/inventory/api/inventory/{loc_id}/{TODAY}'),
            ok_codes=(200,))

    # ── Admin pages / APIs ────────────────────────────────────────────────────
    print('\n── Admin ─────────────────────')
    check('GET /admin/',              client.get('/admin/'),              ok_codes=(200,))
    check('GET /admin/api/companies', client.get('/admin/api/companies'), ok_codes=(200,), json_key='companies')
    check('GET /admin/api/users',     client.get('/admin/api/users'),     ok_codes=(200,), json_key='users')
    check('GET /admin/api/locations', client.get('/admin/api/locations'), ok_codes=(200,), json_key='locations')

    check('POST /admin/api/locations',
        client.post('/admin/api/locations',
            json={'name': 'Smoke Location 2', 'address': '123 Test St', 'phone': '555-0000'}),
        ok_codes=(200, 201))

    # ── Negative / edge cases ─────────────────────────────────────────────────
    print('\n── Edge Cases ────────────────')
    check('GET 404 unknown route',
        client.get('/does/not/exist'),
        ok_codes=(404,))

    check('POST /inventory/api/products (missing name)',
        client.post('/inventory/api/products', json={'brand': 'NoBrand'}),
        ok_codes=(400, 422))

    check('POST /admin/api/locations (missing name)',
        client.post('/admin/api/locations', json={'address': 'No Name St'}),
        ok_codes=(400, 422))

    if loc_id:
        check('POST /inventory/api/inventory/delete (nonexistent date)',
            client.post('/inventory/api/inventory/delete',
                json={'location_id': loc_id, 'snapshot_date': '1900-01-01'}),
            ok_codes=(200, 404))

    # ── Logout ────────────────────────────────────────────────────────────────
    print('\n── Auth teardown ─────────────')
    check('POST /auth/logout', client.post('/auth/logout'), ok_codes=(200, 302))
    check('GET / after logout (should redirect)', client.get('/'), ok_codes=(200, 302))


# ── Summary ────────────────────────────────────────────────────────────────────
print('\n══════════════════════════════════════════')
total   = len(results)
passed  = sum(1 for r in results if r[0])
failed  = total - passed

print(f' RESULTS: {passed}/{total} passed', end='')
if failed:
    print(f'  ({failed} FAILED)')
    print('\n Failed tests:')
    for ok, label, status, body in results:
        if not ok:
            print(f'   [{status}] {label}')
            print(f'         {body}')
else:
    print('  — all green ✓')

try:
    os.makedirs(REPORT_DIR, exist_ok=True)
    report_data = {
        'generated_at': datetime.now().isoformat(timespec='seconds'),
        'total': total,
        'passed': passed,
        'failed': failed,
        'ok': failed == 0,
        'results': [
            {
                'ok': ok,
                'label': label,
                'status': status,
                'body': body,
            }
            for ok, label, status, body in results
        ],
    }
    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        json.dump(report_data, f, indent=2)
    with open(LATEST_REPORT_PATH, 'w', encoding='utf-8') as f:
        json.dump(report_data, f, indent=2)
    print(f' Report written: {REPORT_PATH}')
    print(f' Latest report:  {LATEST_REPORT_PATH}')
except Exception as e:
    print(f' {WARN} Report write failed: {e}')

print('══════════════════════════════════════════\n')

sys.exit(0 if failed == 0 else 1)
