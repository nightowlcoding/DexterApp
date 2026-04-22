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

suffix = str(int(time.time()))
username = f"smk{suffix[-8:]}"
email = f"smoke_{suffix}@example.com"
password = "SmokeTest123!"
company = f"SmokeCo_{suffix}"

r = client.get('/health')
check('GET /health', r, expected=200)

r = client.post('/auth/register', data={
    'username': username,
    'email': email,
    'password': password,
    'password_confirm': password,
    'company_name': company,
}, follow_redirects=False)
check('POST /auth/register', r, allowed={302, 303})

r = client.get('/inventory/')
check('GET /inventory/', r, expected=200)

r = client.get('/operations/')
check('GET /operations/', r, expected=200)

r = client.get('/admin/')
check('GET /admin/', r, expected=200)

r = client.post('/inventory/api/products', json={
    'name': f'Test Product {suffix}',
    'category': 'Food',
    'unit_cost': 2.5,
    'unit_price': 5.0,
    'quantity_in_stock': 10,
})
check('POST /inventory/api/products', r, expected=201)
product_id = (r.get_json() or {}).get('product_id')

r = client.get('/inventory/api/products')
check('GET /inventory/api/products', r, expected=200)

if product_id:
    r = client.put(f'/inventory/api/products/{product_id}', json={
        'name': f'Test Product {suffix} Updated',
        'category': 'Food',
        'unit_cost': 3.0,
        'unit_price': 6.0,
        'quantity_in_stock': 12,
    })
    check('PUT /inventory/api/products/<id>', r, expected=200)
else:
    results.append(('PUT /inventory/api/products/<id>', False, -1))

r = client.post('/inventory/api/orders', json={
    'vendor': 'Smoke Vendor',
    'order_items': [{'sku': 'abc', 'qty': 1, 'price': 6.0}],
    'total_price': 6.0,
})
check('POST /inventory/api/orders', r, expected=201)

r = client.get('/inventory/api/orders')
check('GET /inventory/api/orders', r, expected=200)

r = client.post('/operations/api/employees', json={
    'first_name': 'Test',
    'last_name': 'Employee',
    'position': 'Server'
})
check('POST /operations/api/employees', r, expected=201)

r = client.get('/operations/api/employees')
check('GET /operations/api/employees', r, expected=200)

r = client.post('/operations/api/daily-logs', json={
    'log_date': '2026-03-30',
    'shift': 'Day',
    'total_sales': 100.0,
    'sales_by_category': {'food': 70.0, 'bar': 30.0}
})
check('POST /operations/api/daily-logs', r, expected=201)

r = client.post('/operations/api/cash-entries', json={
    'entry_date': '2026-03-30',
    'shift': 'Day',
    'total_cash': 250.0,
    'coins': {'quarters': 20},
    'bills': {'ones': 30}
})
check('POST /operations/api/cash-entries', r, expected=201)

r = client.get('/admin/api/companies')
check('GET /admin/api/companies', r, expected=200)

r = client.get('/admin/api/users')
check('GET /admin/api/users', r, expected=200)

r = client.post('/admin/api/locations', json={
    'name': f'Main Location {suffix}',
    'address': '123 Test St'
})
check('POST /admin/api/locations', r, expected=201)

r = client.get('/admin/api/locations')
check('GET /admin/api/locations', r, expected=200)

r = client.post('/auth/logout', follow_redirects=False)
check('POST /auth/logout', r, allowed={302, 303})

r = client.get('/inventory/')
check('GET /inventory/ after logout', r, expected=401)

failed = [x for x in results if not x[1]]
passed = [x for x in results if x[1]]

print('SMOKE_TEST_SUMMARY')
print(json.dumps({
    'total': len(results),
    'passed': len(passed),
    'failed': len(failed),
    'failures': [{'name': n, 'status': s} for (n, ok, s) in failed],
}, indent=2))
