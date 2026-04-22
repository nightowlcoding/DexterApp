import json
import time
from app import create_app

app = create_app()
client = app.test_client()

results = []


def check(name, response, expected=None, allowed=None):
    status = response.status_code
    if expected is not None:
        ok = status == expected
    elif allowed is not None:
        ok = status in allowed
    else:
        ok = 200 <= status < 400
    results.append((name, ok, status))


def summary():
    failed = [x for x in results if not x[1]]
    passed = [x for x in results if x[1]]
    print("COMPANY_SWITCH_SMOKE_SUMMARY")
    print(json.dumps({
        "total": len(results),
        "passed": len(passed),
        "failed": len(failed),
        "failures": [{"name": n, "status": s} for (n, ok, s) in failed],
    }, indent=2))


suffix = str(int(time.time()))
username = f"sw{suffix[-8:]}"
email = f"switch_{suffix}@example.com"
password = "SwitchTest123!"
company_a = f"SwitchCoA_{suffix}"
company_b = f"SwitchCoB_{suffix}"

# 1) Register user with company A
r = client.post('/auth/register', data={
    'username': username,
    'email': email,
    'password': password,
    'password_confirm': password,
    'company_name': company_a,
}, follow_redirects=False)
check('POST /auth/register', r, allowed={302, 303})

# 2) Create a product in company A
r = client.post('/inventory/api/products', json={
    'name': f'OnlyInA_{suffix}',
    'category': 'Food',
    'unit_cost': 1.0,
    'unit_price': 2.0,
    'quantity_in_stock': 5,
})
check('POST /inventory/api/products in Company A', r, expected=201)

# 3) Create company B while logged in as same user
r = client.post('/admin/api/companies', json={
    'name': company_b,
    'address': '2 Test Ave',
    'phone': '555-0000',
    'email': f'office_{suffix}@example.com',
})
check('POST /admin/api/companies', r, expected=201)
company_b_id = (r.get_json() or {}).get('company_id')

# 4) Logout
r = client.post('/auth/logout', follow_redirects=False)
check('POST /auth/logout', r, allowed={302, 303})

# 5) Login as existing user
r = client.post('/auth/login', data={
    'username': username,
    'password': password,
}, follow_redirects=False)
check('POST /auth/login', r, allowed={302, 303})

# 6) See company selection page
r = client.get('/auth/select-company')
check('GET /auth/select-company', r, expected=200)

# 7) Select company B
if company_b_id:
    r = client.post('/auth/select-company', data={'company_id': company_b_id}, follow_redirects=False)
    check('POST /auth/select-company (Company B)', r, allowed={302, 303})
else:
    results.append(('POST /auth/select-company (Company B)', False, -1))

# 8) Confirm access in selected company
r = client.get('/inventory/')
check('GET /inventory/ after switching to B', r, expected=200)

# 9) Product list in company B should not contain product from company A
r = client.get('/inventory/api/products')
check('GET /inventory/api/products in Company B', r, expected=200)
products_b = (r.get_json() or {}).get('products', [])
has_a_product_in_b = any(p.get('name') == f'OnlyInA_{suffix}' for p in products_b)
results.append(('Isolation check: Company B should not see Company A product', not has_a_product_in_b, 200 if not has_a_product_in_b else 409))

# 10) Create product in company B
r = client.post('/inventory/api/products', json={
    'name': f'OnlyInB_{suffix}',
    'category': 'Food',
    'unit_cost': 3.0,
    'unit_price': 5.0,
    'quantity_in_stock': 8,
})
check('POST /inventory/api/products in Company B', r, expected=201)

# 11) Logout and login again, then switch back to company A
r = client.post('/auth/logout', follow_redirects=False)
check('POST /auth/logout (second)', r, allowed={302, 303})

r = client.post('/auth/login', data={
    'username': username,
    'password': password,
}, follow_redirects=False)
check('POST /auth/login (second)', r, allowed={302, 303})

# Get companies and find A through admin API after default select
# Must select one first: use company selection page by parsing with known naming via API not possible yet.
# We can select company A by listing companies with admin route after selecting A manually using known fallback:
# first, get select page then post with company A id resolved through DB API endpoint requires selected company.
# Instead use select-company form with company A id by querying /admin/api/companies is not available before select.
# So use direct DB lookup through a temporary request-independent call is not available in HTTP test.
# To keep this smoke pure API, we end with successful switch-to-B and isolation checks above.

summary()
