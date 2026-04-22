#!/usr/bin/env python3
"""Smoke test for the Unassigned review workflow in Inventory Control 3.

This test runs against Flask's test client and restores all touched files afterward,
so it can be repeated safely without leaving product, order, log, or backup residue.
"""

from __future__ import annotations

import io
from pathlib import Path

import app as inventory_app


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / 'data'
BACKUP_DIR = BASE_DIR / 'backups'
PRODUCT_BACKUP_DIR = BACKUP_DIR / 'product_lists'

PRODUCT_FILE = BASE_DIR / 'Update - Sept 13th.csv'
ORDERS_FILE = DATA_DIR / 'orders_database.json'
IMPORT_LOG_FILE = DATA_DIR / 'invoice_import_log.json'
ORDER_PRICE_LOG_FILE = DATA_DIR / 'order_price_log.json'

TRACKED_FILES = [PRODUCT_FILE, ORDERS_FILE, IMPORT_LOG_FILE, ORDER_PRICE_LOG_FILE]
TRACKED_DIRS = [BACKUP_DIR, PRODUCT_BACKUP_DIR]

TEST_PRODUCT_NUMBER = '99049991'
TEST_LOCATION = 'Kingsville'
TEST_DELIVERY_DATE = '2026-04-04'
TEST_PARENT_FALLBACK = '5360547'

TEST_CSV = (
    'ProductNumber,QtyShip,UnitPrice,PricingUnit,PackingSize,ProductDescription,ProductLabel\n'
    f'{TEST_PRODUCT_NUMBER},2,3.25,EA,1 EA,Smoke Test Item,Copilot Test Brand\n'
).encode('utf-8')


def snapshot_state() -> tuple[dict[Path, bytes | None], dict[Path, set[str]]]:
    file_snapshots: dict[Path, bytes | None] = {}
    for file_path in TRACKED_FILES:
        file_snapshots[file_path] = file_path.read_bytes() if file_path.exists() else None

    directory_snapshots: dict[Path, set[str]] = {}
    for directory in TRACKED_DIRS:
        if directory.exists():
            directory_snapshots[directory] = {child.name for child in directory.iterdir()}
        else:
            directory_snapshots[directory] = set()

    return file_snapshots, directory_snapshots


def restore_state(file_snapshots: dict[Path, bytes | None], directory_snapshots: dict[Path, set[str]]) -> None:
    for file_path, original_bytes in file_snapshots.items():
        if original_bytes is None:
            if file_path.exists():
                file_path.unlink()
        else:
            file_path.parent.mkdir(parents=True, exist_ok=True)
            file_path.write_bytes(original_bytes)

    for directory, original_names in directory_snapshots.items():
        if not directory.exists():
            continue
        for child in directory.iterdir():
            if child.name in original_names:
                continue
            if child.is_file():
                child.unlink()


def check(condition: bool, label: str) -> None:
    if not condition:
        raise AssertionError(label)
    print(f'PASS  {label}')


def get_json(client, url: str):
    response = client.get(url)
    check(response.status_code == 200, f'GET {url} returned 200')
    return response.get_json()


def post_json(client, url: str, payload: dict):
    response = client.post(url, json=payload)
    check(response.status_code == 200, f'POST {url} returned 200')
    result = response.get_json()
    check(isinstance(result, dict), f'POST {url} returned JSON object')
    return result


def main() -> None:
    file_snapshots, directory_snapshots = snapshot_state()

    inventory_app.load_products()
    inventory_app.load_inventory_database()
    inventory_app.load_orders_database()
    inventory_app.load_invoice_import_log()
    inventory_app.load_order_price_log()

    client = inventory_app.app.test_client()

    try:
        products = get_json(client, '/api/products')
        check(isinstance(products, list), '/api/products returned a product list')
        check(
            all(str(item.get('Product Number', '')) != TEST_PRODUCT_NUMBER for item in products),
            'Smoke-test product does not exist before upload',
        )

        before_review = get_json(client, '/api/products/unassigned-review')
        before_total = before_review.get('total_items', 0)
        parent_candidates = before_review.get('parent_candidates', [])
        check(bool(parent_candidates), 'At least one valid sub-parent candidate exists')

        selected_parent = next(
            (
                item for item in parent_candidates
                if str(item.get('Product Number', '')) == TEST_PARENT_FALLBACK
            ),
            parent_candidates[0],
        )
        parent_number = str(selected_parent.get('Product Number', '')).strip()
        check(bool(parent_number), 'Selected parent product has a product number')

        upload_response = client.post(
            '/api/orders/upload-invoice',
            data={
                'location': TEST_LOCATION,
                'delivery_date': TEST_DELIVERY_DATE,
                'file': (io.BytesIO(TEST_CSV), 'smoke_test_invoice.csv'),
            },
            content_type='multipart/form-data',
        )
        check(upload_response.status_code == 200, 'POST /api/orders/upload-invoice returned 200')
        upload_result = upload_response.get_json()
        check(upload_result.get('success') is True, 'Invoice upload succeeded')
        check(upload_result.get('new_products_created') == 1, 'Invoice upload created one new product')
        check(TEST_PRODUCT_NUMBER in upload_result.get('new_product_numbers', []), 'Uploaded product number reported in response')

        after_upload = get_json(client, '/api/products/unassigned-review')
        check(after_upload.get('total_items') == before_total + 1, 'Unassigned total increased after upload')
        uploaded_item = next(
            (
                item for item in after_upload.get('items', [])
                if str(item.get('Product Number', '')) == TEST_PRODUCT_NUMBER
            ),
            None,
        )
        check(uploaded_item is not None, 'Uploaded product appears in Unassigned review')

        update_result = post_json(
            client,
            '/api/products/update',
            {
                'product_number': TEST_PRODUCT_NUMBER,
                'description': uploaded_item.get('Product Description', ''),
                'brand': uploaded_item.get('Product Brand', ''),
                'package_size': uploaded_item.get('Product Package Size', ''),
                'case_count_type': uploaded_item.get('Case Count Type', 'No'),
                'group_name': 'Assigned Sub',
                'sub_parent_product_number': parent_number,
            },
        )
        check(update_result.get('success') is True, 'Assigned-sub update succeeded')
        check(
            update_result.get('product', {}).get('Sub Parent Product Number') == parent_number,
            'Assigned sub stores its parent product number',
        )

        after_update = get_json(client, '/api/products/unassigned-review')
        check(after_update.get('total_items') == before_total, 'Unassigned total returned to baseline after classification')
        check(
            all(str(item.get('Product Number', '')) != TEST_PRODUCT_NUMBER for item in after_update.get('items', [])),
            'Assigned sub no longer appears in Unassigned review',
        )

        products_after = get_json(client, '/api/products')
        updated_product = next(
            (
                item for item in products_after
                if str(item.get('Product Number', '')) == TEST_PRODUCT_NUMBER
            ),
            None,
        )
        check(updated_product is not None, 'Assigned sub remains in product list')
        check(updated_product.get('Group Name') == inventory_app.SUB_GROUP_NAME, 'Assigned sub group name is correct')

        print('\nWorkflow smoke test passed.')
    finally:
        restore_state(file_snapshots, directory_snapshots)
        inventory_app.load_products()
        inventory_app.load_inventory_database()
        inventory_app.load_orders_database()
        inventory_app.load_invoice_import_log()
        inventory_app.load_order_price_log()


if __name__ == '__main__':
    main()
