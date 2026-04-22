import sys
# Ensure Unicode characters in print() work on Windows terminals (cp1252 → utf-8)
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

from flask import Flask, render_template_string, request, jsonify, send_file
import pandas as pd
import json
import os
import math
import re
import io
from datetime import datetime, date
from datetime import timedelta

# ML trend analysis module (requires: pip install scikit-learn numpy)
# Provides per-product demand trends, price drift, and day-of-week patterns.
from ml_trends import analyze_product_trends, analyze_order_impact

app = Flask(__name__)

# Global data storage
inventory_data = {}
products_list = []
order_data = {}  # Store order estimates by location and date
invoice_import_log = []  # Log of all invoice imports
order_price_log = []  # Price observations from uploaded order CSVs

PRODUCT_COLUMNS = [
    'Product Number',
    'Product Description',
    'Product Brand',
    'Product Package Size',
    'Group Name',
    'Case Count Type',
    'Sub Parent Product Number'
]

SUB_GROUP_NAME = 'Assigned Sub'

# Products that should show case count instead of unit count in orders
# For these products, do not multiply by package size when importing invoices
CASE_COUNT_PRODUCTS = [
    '2725042',
    '2720977',
    '2725661',
    '5314208',
    '3408822',
    '4558003',
    '2571705',
    '6911663',
    '1552124',
    '6083968',
    '7979586'
]

# Paths - Using relative paths for portability
base_dir = os.path.dirname(os.path.abspath(__file__))
data_dir = os.path.join(base_dir, 'data')
backup_dir = os.path.join(base_dir, 'backups')
export_dir = os.path.join(base_dir, 'exports')

# Create directories if they don't exist
os.makedirs(data_dir, exist_ok=True)
os.makedirs(backup_dir, exist_ok=True)
os.makedirs(export_dir, exist_ok=True)

product_backup_dir = os.path.join(backup_dir, 'product_lists')
os.makedirs(product_backup_dir, exist_ok=True)


def _normalize_group_name(value, default='OTHER'):
    text = str(value or '').strip()
    return text or default


def _normalize_sub_parent_product_number(value):
    return _normalize_product_number(value)


def _normalize_product_records(records):
    normalized_records = []
    for item in records or []:
        product_number = _normalize_product_number(item.get('Product Number', ''))
        group_name = _normalize_group_name(item.get('Group Name', 'OTHER'))
        sub_parent_product_number = _normalize_sub_parent_product_number(item.get('Sub Parent Product Number', ''))

        if group_name.strip().upper() != SUB_GROUP_NAME.upper():
            sub_parent_product_number = ''
        elif sub_parent_product_number == product_number:
            sub_parent_product_number = ''

        normalized_records.append({
            'Product Number': product_number,
            'Product Description': str(item.get('Product Description', '') or '').strip(),
            'Product Brand': str(item.get('Product Brand', '') or '').strip(),
            'Product Package Size': str(item.get('Product Package Size', '') or '').strip(),
            'Group Name': group_name,
            'Case Count Type': str(item.get('Case Count Type', 'No') or 'No').strip() or 'No',
            'Sub Parent Product Number': sub_parent_product_number
        })

    return normalized_records


def _load_latest_product_backup():
    try:
        backup_files = sorted(
            [name for name in os.listdir(product_backup_dir) if name.lower().endswith('.json')],
            reverse=True
        )
        for filename in backup_files:
            backup_file = os.path.join(product_backup_dir, filename)
            with open(backup_file, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, list):
                return _normalize_product_records(loaded), backup_file
    except Exception as e:
        print(f"Error loading product backup: {e}")
    return [], ''


def save_product_list_backup():
    try:
        timestamp = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
        backup_file = os.path.join(product_backup_dir, f'products_{timestamp}.json')
        with open(backup_file, 'w', encoding='utf-8') as f:
            json.dump(products_list, f, indent=2)
    except Exception as e:
        print(f"Error saving backup: {e}")


def load_products():
    global products_list
    try:
        inventory_path = os.path.join(base_dir, 'Update - Sept 13th.csv')
        if os.path.exists(inventory_path):
            df = pd.read_csv(inventory_path)
            for col in PRODUCT_COLUMNS:
                if col not in df.columns:
                    if col == 'Case Count Type':
                        df[col] = 'No'
                    elif col == 'Group Name':
                        df[col] = 'OTHER'
                    else:
                        df[col] = ''

            df = df[PRODUCT_COLUMNS]
            df = df.fillna({
                'Product Number': '',
                'Product Description': '',
                'Product Brand': '',
                'Product Package Size': '',
                'Group Name': 'OTHER',
                'Case Count Type': 'No',
                'Sub Parent Product Number': ''
            })
            products_list = _normalize_product_records(df.to_dict('records'))
            print(f"✓ Loaded {len(products_list)} products")
        else:
            print(f"Warning: Product file not found at {inventory_path}")
            products_list, backup_file = _load_latest_product_backup()
            if products_list:
                print(f"✓ Loaded {len(products_list)} products from latest backup: {os.path.basename(backup_file)}")
            else:
                print('Warning: No valid product backup found in backups/product_lists')
                products_list = []
    except Exception as e:
        print(f"Error loading products: {e}")
        products_list = []


def save_products_to_csv():
    """Save current product list back to CSV file with backup"""
    try:
        # Create backup of original file
        inventory_path = os.path.join(base_dir, 'Update - Sept 13th.csv')
        if os.path.exists(inventory_path):
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            backup_path = os.path.join(backup_dir, f'Update_Sept_13th_backup_{timestamp}.csv')
            pd.read_csv(inventory_path).to_csv(backup_path, index=False)
        
        # Ensure all products have required columns with proper defaults
        required_columns = PRODUCT_COLUMNS
        
        cleaned_products = []
        for product in products_list:
            cleaned_product = {
                'Product Number': str(product.get('Product Number', '')),
                'Product Description': str(product.get('Product Description', '')),
                'Product Brand': str(product.get('Product Brand', '')),
                'Product Package Size': str(product.get('Product Package Size', '')),
                'Group Name': _normalize_group_name(product.get('Group Name', 'OTHER')),
                'Case Count Type': str(product.get('Case Count Type', 'No')),
                'Sub Parent Product Number': _normalize_sub_parent_product_number(product.get('Sub Parent Product Number', ''))
            }
            cleaned_products.append(cleaned_product)
        
        # Save updated product list with explicit column order
        df = pd.DataFrame(cleaned_products, columns=required_columns)
        df.to_csv(inventory_path, index=False)
        print(f"✓ Saved {len(cleaned_products)} products to CSV")
        
        # Save JSON backup as well
        save_product_list_backup()
        
        # Don't reload - keep current in-memory state
        # This prevents losing newly added products or reordered items
        return True
    except Exception as e:
        print(f"Error saving products to CSV: {e}")
        import traceback
        traceback.print_exc()
        return False


def reload_products_from_csv():
    """Reload products from CSV file into memory"""
    global products_list
    try:
        inventory_path = os.path.join(base_dir, 'Update - Sept 13th.csv')
        if os.path.exists(inventory_path):
            df = pd.read_csv(inventory_path)
            # Ensure required columns exist
            required_columns = PRODUCT_COLUMNS
            
            # Add missing columns if they don't exist
            for col in required_columns:
                if col not in df.columns:
                    if col == 'Case Count Type':
                        df[col] = 'No'
                    elif col == 'Sub Parent Product Number':
                        df[col] = ''
                    else:
                        df[col] = ''
            
            # Select only required columns
            df = df[required_columns]
            df = df.fillna({
                'Product Number': '',
                'Product Description': '',
                'Product Brand': '',
                'Product Package Size': '',
                'Group Name': 'OTHER',
                'Case Count Type': 'No',
                'Sub Parent Product Number': ''
            })
            products_list = _normalize_product_records(df.to_dict('records'))
            print(f"✓ Reloaded {len(products_list)} products from CSV")
        else:
            print(f"Warning: Product file not found at {inventory_path}")
            products_list, backup_file = _load_latest_product_backup()
            if products_list:
                print(f"✓ Reloaded {len(products_list)} products from latest backup: {os.path.basename(backup_file)}")
            else:
                print("Warning: No valid product backup found in backups/product_lists")
                products_list = []
    except Exception as e:
        print(f"Error reloading products: {e}")


def load_inventory_database():
    """Load inventory database from disk"""
    global inventory_data
    try:
        db_path = os.path.join(data_dir, 'inventory_database.json')
        if os.path.exists(db_path):
            with open(db_path, 'r') as f:
                inventory_data = json.load(f)
        else:
            inventory_data = {}
    except Exception as e:
        print(f"Error loading database: {e}")
        inventory_data = {}


def save_inventory_database():
    """Save inventory database to disk"""
    try:
        db_path = os.path.join(data_dir, 'inventory_database.json')
        with open(db_path, 'w') as f:
            json.dump(inventory_data, f, indent=2)
    except Exception as e:
        print(f"Error saving database: {e}")


def load_orders_database():
    """Load order database from disk"""
    global order_data
    try:
        db_path = os.path.join(data_dir, 'orders_database.json')
        if os.path.exists(db_path):
            with open(db_path, 'r') as f:
                order_data = json.load(f)
        else:
            order_data = {}
    except Exception as e:
        print(f"Error loading order database: {e}")
        order_data = {}


def save_orders_database():
    """Save order database to disk"""
    try:
        db_path = os.path.join(data_dir, 'orders_database.json')
        with open(db_path, 'w') as f:
            json.dump(order_data, f, indent=2)
    except Exception as e:
        print(f"Error saving order database: {e}")


def load_order_price_log():
    """Load order price log from disk"""
    global order_price_log
    try:
        log_path = os.path.join(data_dir, 'order_price_log.json')
        if os.path.exists(log_path):
            with open(log_path, 'r') as f:
                order_price_log = json.load(f)
        else:
            order_price_log = []
    except Exception as e:
        print(f"Error loading order price log: {e}")
        order_price_log = []


def save_order_price_log():
    """Save order price log to disk"""
    try:
        log_path = os.path.join(data_dir, 'order_price_log.json')
        with open(log_path, 'w') as f:
            json.dump(order_price_log, f, indent=2)
    except Exception as e:
        print(f"Error saving order price log: {e}")


def add_order_price_entry(location, order_date, filename, product_prices, product_extended_prices=None):
    """Add an order CSV price observation entry"""
    global order_price_log

    entry_id = f"ORDP-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    entry = {
        'entry_id': entry_id,
        'timestamp': datetime.now().isoformat(),
        'location': location,
        'order_date': order_date,
        'filename': filename,
        'product_prices': product_prices or {},
        'product_extended_prices': product_extended_prices or {}
    }

    order_price_log.append(entry)
    save_order_price_log()
    return entry_id


def load_invoice_import_log():
    """Load invoice import log from disk"""
    global invoice_import_log
    try:
        log_path = os.path.join(data_dir, 'invoice_import_log.json')
        if os.path.exists(log_path):
            with open(log_path, 'r') as f:
                invoice_import_log = json.load(f)
        else:
            invoice_import_log = []
    except Exception as e:
        print(f"Error loading invoice import log: {e}")
        invoice_import_log = []


def save_invoice_import_log():
    """Save invoice import log to disk"""
    try:
        log_path = os.path.join(data_dir, 'invoice_import_log.json')
        with open(log_path, 'w') as f:
            json.dump(invoice_import_log, f, indent=2)
    except Exception as e:
        print(f"Error saving invoice import log: {e}")


def _normalize_product_number(value):
    """Normalize mixed product-number formats, including spreadsheet float strings."""
    if value is None:
        return ''

    if isinstance(value, int):
        return str(value)

    if isinstance(value, float):
        if math.isnan(value):
            return ''
        if value.is_integer():
            return str(int(value))
        return str(value).strip()

    text = str(value).strip()
    if not text or text.upper() == 'NAN':
        return ''

    if re.fullmatch(r'-?\d+\.0+', text):
        return text.split('.', 1)[0]

    return text


def _find_product(product_num):
    """Return product record by product number."""
    normalized_num = _normalize_product_number(product_num)
    if not normalized_num:
        return None

    return next(
        (p for p in products_list if _normalize_product_number(p.get('Product Number', '')) == normalized_num),
        None
    )


def _is_unassigned_product(product):
    """Return True when a product is still unassigned for review."""
    if not isinstance(product, dict):
        return False
    return _normalize_group_name(product.get('Group Name', '')).strip().upper() == 'UNASSIGNED'


def _is_assigned_sub_product(product):
    """Return True when a product is classified as a sub."""
    if not isinstance(product, dict):
        return False
    return _normalize_group_name(product.get('Group Name', '')).strip().upper() == SUB_GROUP_NAME.upper()


def _list_sub_parent_candidates(exclude_product_number=''):
    """Return products that are valid parent items for subs."""
    excluded = _normalize_product_number(exclude_product_number)
    candidates = []
    for product in products_list:
        product_num = _normalize_product_number(product.get('Product Number', ''))
        if not product_num or product_num == excluded:
            continue
        if _is_unassigned_product(product) or _is_assigned_sub_product(product):
            continue
        candidates.append(product)
    return candidates


def _validate_sub_parent_assignment(product_num, parent_product_number):
    """Validate sub-parent relationship input and return the normalized parent number."""
    normalized_product_num = _normalize_product_number(product_num)
    normalized_parent_num = _normalize_sub_parent_product_number(parent_product_number)

    if not normalized_parent_num:
        return False, 'Parent product number is required for an assigned sub', ''
    if normalized_parent_num == normalized_product_num:
        return False, 'A sub cannot point to itself', ''

    parent_product = _find_product(normalized_parent_num)
    if parent_product is None:
        return False, 'Parent product was not found', ''
    if _is_unassigned_product(parent_product):
        return False, 'Parent product cannot still be Unassigned', ''
    if _is_assigned_sub_product(parent_product):
        return False, 'Parent product cannot be another assigned sub', ''

    return True, '', normalized_parent_num


def _build_product_mix_rollup_maps():
    """Return display-order product groups where assigned subs roll into their parent product."""
    product_lookup = {}
    for product in products_list:
        product_num = _normalize_product_number(product.get('Product Number', ''))
        if product_num:
            product_lookup[product_num] = product

    child_to_parent = {}
    for product in products_list:
        product_num = _normalize_product_number(product.get('Product Number', ''))
        if not product_num or not _is_assigned_sub_product(product):
            continue

        parent_num = _normalize_sub_parent_product_number(product.get('Sub Parent Product Number', ''))
        parent_product = product_lookup.get(parent_num)
        if not parent_product or parent_num == product_num:
            continue
        if _is_unassigned_product(parent_product) or _is_assigned_sub_product(parent_product):
            continue

        child_to_parent[product_num] = parent_num

    member_numbers_by_display = {}
    display_products = []
    seen_display_numbers = set()

    for product in products_list:
        product_num = _normalize_product_number(product.get('Product Number', ''))
        if not product_num:
            continue

        display_num = child_to_parent.get(product_num, product_num)
        display_product = product_lookup.get(display_num, product)

        if display_num not in seen_display_numbers:
            display_products.append(display_product)
            seen_display_numbers.add(display_num)

        members = member_numbers_by_display.setdefault(display_num, [])
        if display_num not in members:
            members.append(display_num)
        if product_num != display_num and product_num not in members:
            members.append(product_num)

    return {
        'product_lookup': product_lookup,
        'child_to_parent': child_to_parent,
        'member_numbers_by_display': member_numbers_by_display,
        'display_products': display_products,
    }


def _move_product_to_end(product_num):
    """Move a product to the end of the list while preserving all others in place."""
    normalized_product_num = _normalize_product_number(product_num)
    if not normalized_product_num:
        return

    for index, product in enumerate(products_list):
        if _normalize_product_number(product.get('Product Number', '')) == normalized_product_num:
            products_list.append(products_list.pop(index))
            return


def add_invoice_import_entry(location, delivery_date, filename, products_imported, new_products, matched_count, product_prices=None, line_items=None, import_id=None):
    """Add an entry to the invoice import log"""
    global invoice_import_log
    
    import_id = import_id or f"INV-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    
    entry = {
        'import_id': import_id,
        'timestamp': datetime.now().isoformat(),
        'filename': filename,
        'location': location,
        'delivery_date': delivery_date,
        'matched_count': matched_count,
        'new_products_created': len(new_products),
        'new_product_numbers': new_products,
        'total_products': len(products_imported),
        'products': products_imported,
        'product_prices': product_prices or {},
        'line_items': line_items or []
    }

    invoice_import_log.append(entry)
    save_invoice_import_log()

    return import_id


def _safe_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_bool_value(value, default=False):
    if value is None:
        return default
    return str(value).strip().lower() in ('1', 'true', 'yes', 'on')


def _all_metrics_zero(*values, tolerance=0.0001):
    return all(abs(_safe_float(value, 0.0)) <= tolerance for value in values)


def _parse_iso_date(date_str):
    try:
        return datetime.strptime(str(date_str), '%Y-%m-%d').date()
    except Exception:
        return None


def _parse_case_pack_multiplier(package_size):
    """Parse package-size multiplier from strings like '4/5LB' or '12/6/3.5 OZ'."""
    if not package_size:
        return 1

    text = str(package_size).strip().lower()
    if not text:
        return 1

    # Single-pack notations are unit-level, not case multipliers.
    if '/' not in text:
        if re.search(r'\b(ea|each|ct|count|pc|piece|pieces)\b', text):
            return 1
        return 1

    segments = [seg.strip() for seg in text.split('/') if str(seg).strip()]
    if not segments:
        return 1

    first_match = re.match(r'^\s*(\d+)', segments[0])
    if not first_match:
        return 1
    n1 = int(first_match.group(1))
    if n1 <= 0:
        return 1

    # Nested-pack format (e.g., 12/6/3.5 oz) => 12 * 6 units.
    if len(segments) >= 3:
        second_match = re.match(r'^\s*(\d+)', segments[1])
        if second_match:
            n2 = int(second_match.group(1))
            if n2 > 0:
                return n1 * n2

    # Standard case format (e.g., 4/5lb) => 4 units per case.
    return n1


def _is_case_count_product(product):
    """Return True when product quantities should remain in case-count units."""
    product_num = str(product.get('Product Number', '')).strip()
    case_count_type = str(product.get('Case Count Type', 'No')).strip().upper()
    return case_count_type == 'YES' or product_num in CASE_COUNT_PRODUCTS


def _normalize_possible_case_qty(raw_qty, multiplier, is_case_count):
    """Convert case qty to units unless it already appears unit-normalized."""
    raw = max(0.0, _safe_float(raw_qty, 0.0))
    if raw <= 0:
        return 0.0

    if is_case_count or multiplier <= 1:
        return raw

    ratio = raw / multiplier
    if raw >= multiplier and abs(ratio - round(ratio)) < 1e-6:
        # Likely already normalized to units.
        return raw

    return raw * multiplier


def _build_invoice_import_units_lookup(location, start_date, end_date):
    """Build (date_str, product_num) -> imported_qty_in_inventory_units lookup."""
    lookup = {}
    for entry in invoice_import_log:
        if str(entry.get('location', '')).strip() != location:
            continue

        delivery_date_str = str(entry.get('delivery_date', '')).strip()
        delivery_date = _parse_iso_date(delivery_date_str)
        if delivery_date is None:
            continue
        if delivery_date < start_date or delivery_date > end_date:
            continue

        products = entry.get('products', {})
        if not isinstance(products, dict):
            continue

        for product_num, qty in products.items():
            key = (delivery_date_str, str(product_num).strip())
            lookup[key] = lookup.get(key, 0.0) + max(0.0, _safe_float(qty, 0.0))
    return lookup


def _normalize_order_qty_to_inventory_units(product, order_date, raw_qty, invoice_units_lookup):
    """
    Normalize a stored order quantity to inventory units.
    - Invoice-imported portion is already in inventory units.
    - Remaining portion is treated as case quantity unless product is case-count.
    """
    raw_qty_val = max(0.0, _safe_float(raw_qty, 0.0))
    if raw_qty_val <= 0:
        return 0.0

    product_num = str(product.get('Product Number', '')).strip()
    order_date_str = order_date.isoformat()
    is_case_count = _is_case_count_product(product)
    multiplier = _parse_case_pack_multiplier(product.get('Product Package Size', ''))
    imported_units_raw = 0.0

    if invoice_units_lookup is not None:
        imported_units_raw = max(0.0, _safe_float(invoice_units_lookup.get((order_date_str, product_num), 0.0), 0.0))

    imported_units_raw = min(imported_units_raw, raw_qty_val)
    imported_units = _normalize_possible_case_qty(imported_units_raw, multiplier, is_case_count)
    remaining_qty = raw_qty_val - imported_units_raw
    remaining_units = _normalize_possible_case_qty(remaining_qty, multiplier, is_case_count)

    return imported_units + remaining_units


def _weekly_8day_windows(start_date, end_date):
    """Generate Sunday -> following Monday (8-day) windows fully contained in range."""
    windows = []
    if start_date > end_date:
        return windows

    # Python weekday: Monday=0 ... Sunday=6
    offset_to_sunday = (6 - start_date.weekday()) % 7
    current_start = start_date + timedelta(days=offset_to_sunday)

    while True:
        current_end = current_start + timedelta(days=8)
        if current_end > end_date:
            break
        windows.append((current_start, current_end))
        current_start = current_start + timedelta(days=7)

    return windows


def _find_nearest_inventory_snapshot(target_date, parsed_snapshots, tolerance_days=2, prefer='earlier'):
    """Find the nearest inventory snapshot date within tolerance.

    Ties are resolved toward earlier dates for start boundaries and later dates for end boundaries.
    """
    best_match = None
    best_rank = None

    for snapshot_date, snapshot_key, snapshot_data in parsed_snapshots:
        delta_days = abs((snapshot_date - target_date).days)
        if delta_days > tolerance_days:
            continue

        if prefer == 'later':
            tie_rank = 0 if snapshot_date >= target_date else 1
            date_rank = -snapshot_date.toordinal()
        else:
            tie_rank = 0 if snapshot_date <= target_date else 1
            date_rank = snapshot_date.toordinal()

        rank = (delta_days, tie_rank, date_rank)
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best_match = {
                'date': snapshot_date,
                'key': snapshot_key,
                'snapshot': snapshot_data,
                'delta_days': delta_days
            }

    return best_match


def _velocity_profile(avg_daily_usage):
    """Return velocity band, target DOS midpoint, and upper DOS bound."""
    if avg_daily_usage >= 2.0:
        return 'fast', 6.0, 7.0
    if avg_daily_usage >= 0.5:
        return 'medium', 10.0, 12.0
    return 'slow', 15.0, 18.0


def _latest_unit_cost_for_product(location, product_num, as_of_date):
    """Find latest observed unit price from invoice imports and order-price logs up to as_of_date."""
    latest_date = None
    latest_price = 0.0
    product_num = str(product_num)

    def consider_price(candidate_date_str, candidate_location, price_map):
        nonlocal latest_date, latest_price
        if str(candidate_location).strip() != location:
            return
        if not isinstance(price_map, dict):
            return
        if product_num not in price_map:
            return

        parsed_date = _parse_iso_date(candidate_date_str)
        if parsed_date is None or parsed_date > as_of_date:
            return

        price_val = _safe_float(price_map.get(product_num), 0.0)
        if price_val <= 0:
            return

        if latest_date is None or parsed_date > latest_date:
            latest_date = parsed_date
            latest_price = price_val

    for entry in invoice_import_log:
        consider_price(entry.get('delivery_date'), entry.get('location'), entry.get('product_prices'))

    for entry in order_price_log:
        consider_price(entry.get('order_date'), entry.get('location'), entry.get('product_prices'))

    return round(latest_price, 4)


def build_weekly_usage_report(location, start_date_str, end_date_str, include_zero_rows=False):
    """
    Build weekly usage report with 8-day Sunday->Monday windows.
    Output order strictly follows products_list order.
    """
    start_date = _parse_iso_date(start_date_str)
    end_date = _parse_iso_date(end_date_str)
    if not start_date or not end_date:
        raise ValueError('Start date and end date must use YYYY-MM-DD format.')
    if start_date > end_date:
        raise ValueError('Start date must be before end date.')

    location_inventory = inventory_data.get(location, {}) or {}
    location_orders = order_data.get(location, {}) or {}
    invoice_units_lookup = _build_invoice_import_units_lookup(location, start_date, end_date)
    snapshot_tolerance_days = 2

    parsed_inventory_snapshots = []
    for snapshot_key, snapshot_data in location_inventory.items():
        snapshot_date = _parse_iso_date(snapshot_key)
        if snapshot_date is None:
            continue
        parsed_inventory_snapshots.append((snapshot_date, snapshot_key, snapshot_data if isinstance(snapshot_data, dict) else {}))

    parsed_inventory_snapshots.sort(key=lambda item: item[0])

    windows = _weekly_8day_windows(start_date, end_date)
    if not windows:
        return {
            'rows': [],
            'windows_used': [],
            'windows_skipped': [],
            'location': location,
            'start_date': start_date_str,
            'end_date': end_date_str,
            'total_rows': 0,
            'message': 'No full Sunday-to-following-Monday (8-day) windows in the selected range.'
        }

    # Parse order events once for efficient per-window aggregation.
    parsed_orders = []
    for order_date_str, product_map in location_orders.items():
        parsed_date = _parse_iso_date(order_date_str)
        if parsed_date is None:
            continue
        parsed_orders.append((parsed_date, product_map if isinstance(product_map, dict) else {}))

    parsed_orders.sort(key=lambda x: x[0])

    rollup_state = _build_product_mix_rollup_maps()
    product_lookup = rollup_state['product_lookup']
    member_numbers_by_display = rollup_state['member_numbers_by_display']
    display_products = rollup_state['display_products']

    valid_windows = []
    skipped_windows = []

    for window_start, window_end in windows:
        start_key = window_start.isoformat()
        end_key = window_end.isoformat()

        start_match = _find_nearest_inventory_snapshot(
            window_start,
            parsed_inventory_snapshots,
            tolerance_days=snapshot_tolerance_days,
            prefer='earlier'
        )
        end_match = _find_nearest_inventory_snapshot(
            window_end,
            parsed_inventory_snapshots,
            tolerance_days=snapshot_tolerance_days,
            prefer='later'
        )

        if not start_match or not end_match:
            missing_parts = []
            if not start_match:
                missing_parts.append('start boundary')
            if not end_match:
                missing_parts.append('end boundary')
            skipped_windows.append({
                'window_start': start_key,
                'window_end': end_key,
                'reason': 'Missing nearby inventory snapshot for ' + ' and '.join(missing_parts) + f' within {snapshot_tolerance_days} day(s).'
            })
            continue

        valid_windows.append({
            'window_start': window_start,
            'window_end': window_end,
            'start_snapshot': start_match['snapshot'],
            'end_snapshot': end_match['snapshot'],
            'start_snapshot_date': start_match['key'],
            'end_snapshot_date': end_match['key'],
            'start_snapshot_offset_days': start_match['delta_days'],
            'end_snapshot_offset_days': end_match['delta_days']
        })

    # Per-product usage history (for rolling average) in canonical product-list order.
    product_usage_history = {
        _normalize_product_number(product.get('Product Number', '')): []
        for product in display_products
        if _normalize_product_number(product.get('Product Number', ''))
    }
    rows = []

    for product_index, product in enumerate(display_products):
        product_num = _normalize_product_number(product.get('Product Number', ''))
        if not product_num:
            continue

        member_numbers = member_numbers_by_display.get(product_num, [product_num])

        description = product.get('Product Description', '')
        brand = product.get('Product Brand', '')
        package_size = product.get('Product Package Size', '')
        group_name = product.get('Group Name', '')
        case_count_type = str(product.get('Case Count Type', 'No'))

        for window_meta in valid_windows:
            window_start = window_meta['window_start']
            window_end = window_meta['window_end']
            start_snapshot = window_meta['start_snapshot']
            end_snapshot = window_meta['end_snapshot']
            begin_inv = sum(_safe_float(start_snapshot.get(member_num, 0), 0.0) for member_num in member_numbers)
            ending_inv = sum(_safe_float(end_snapshot.get(member_num, 0), 0.0) for member_num in member_numbers)

            total_orders = 0.0
            for order_date, product_map in parsed_orders:
                # Match analyze_order_impact style: orders in (start, end]
                if window_start < order_date <= window_end:
                    for member_num in member_numbers:
                        member_product = product_lookup.get(member_num, product)
                        total_orders += _normalize_order_qty_to_inventory_units(
                            member_product,
                            order_date,
                            product_map.get(member_num, 0),
                            invoice_units_lookup
                        )

            usage = max(0.0, begin_inv + total_orders - ending_inv)
            product_usage_history[product_num].append(usage)

            trailing_windows = product_usage_history[product_num][-4:]
            avg_weekly_usage = (sum(trailing_windows) / len(trailing_windows)) if trailing_windows else 0.0
            avg_daily_usage = avg_weekly_usage / 8.0 if avg_weekly_usage > 0 else 0.0

            velocity_band, target_dos, upper_dos = _velocity_profile(avg_daily_usage)

            days_of_supply = (ending_inv / avg_daily_usage) if avg_daily_usage > 0 else 0.0

            lead_time_days = 2.0
            safety_days = 1.0
            reorder_point = avg_daily_usage * (lead_time_days + safety_days)
            target_stock = avg_daily_usage * target_dos
            on_order_qty = 0.0
            suggested_order_qty = max(0.0, target_stock - ending_inv - on_order_qty)
            do_not_order = avg_daily_usage > 0 and days_of_supply > upper_dos

            unit_cost = _latest_unit_cost_for_product(location, product_num, window_end)
            on_hand_value = ending_inv * unit_cost
            excess_qty = max(0.0, ending_inv - target_stock)
            excess_value = excess_qty * unit_cost

            if (not include_zero_rows and _all_metrics_zero(
                begin_inv,
                total_orders,
                ending_inv,
                usage,
                avg_daily_usage,
                on_hand_value,
                excess_qty,
                excess_value
            )):
                continue

            rows.append({
                'row_order': len(rows),
                'product_order_index': product_index,
                'product_number': product_num,
                'description': description,
                'brand': brand,
                'package_size': package_size,
                'group': group_name,
                'case_count_type': case_count_type,
                'member_product_numbers': member_numbers,
                'rolled_up_sub_count': max(0, len(member_numbers) - 1),
                'window_start': window_start.isoformat(),
                'window_end': window_end.isoformat(),
                'start_snapshot_date': window_meta['start_snapshot_date'],
                'end_snapshot_date': window_meta['end_snapshot_date'],
                'start_snapshot_offset_days': window_meta['start_snapshot_offset_days'],
                'end_snapshot_offset_days': window_meta['end_snapshot_offset_days'],
                'window_days': 8,
                'beginning_inventory': round(begin_inv, 2),
                'total_orders': round(total_orders, 2),
                'ending_inventory': round(ending_inv, 2),
                'usage': round(usage, 2),
                'avg_8day_usage_4w': round(avg_weekly_usage, 2),
                'avg_weekly_usage_4w': round(avg_weekly_usage, 2),
                'avg_daily_usage_4w': round(avg_daily_usage, 4),
                'velocity_band': velocity_band,
                'days_of_supply': round(days_of_supply, 2),
                'target_days_of_supply': round(target_dos, 2),
                'reorder_point': round(reorder_point, 2),
                'target_stock': round(target_stock, 2),
                'on_order_qty': round(on_order_qty, 2),
                'suggested_order_qty': round(suggested_order_qty, 2),
                'do_not_order': bool(do_not_order),
                'unit_cost': round(unit_cost, 4),
                'on_hand_value': round(on_hand_value, 2),
                'excess_qty': round(excess_qty, 2),
                'excess_value': round(excess_value, 2)
            })

    return {
        'rows': rows,
        'windows_used': [
            {
                'window_start': window_meta['window_start'].isoformat(),
                'window_end': window_meta['window_end'].isoformat(),
                'start_snapshot_date': window_meta['start_snapshot_date'],
                'end_snapshot_date': window_meta['end_snapshot_date'],
                'start_snapshot_offset_days': window_meta['start_snapshot_offset_days'],
                'end_snapshot_offset_days': window_meta['end_snapshot_offset_days']
            }
            for window_meta in valid_windows
        ],
        'windows_skipped': skipped_windows,
        'location': location,
        'start_date': start_date_str,
        'end_date': end_date_str,
        'total_rows': len(rows),
        'total_products': len(product_usage_history),
        'assumptions': {
            'week_definition': 'Sunday to following Monday (8 days)',
            'window_policy': 'Use nearest inventory snapshot within tolerance for each boundary, otherwise skip window',
            'boundary_snapshot_tolerance_days': snapshot_tolerance_days,
            'lead_time_days': 2,
            'safety_days': 1,
            'service_level_mode': 'lean'
        }
    }


def build_period_usage_report(location, from_date_str, to_date_str, include_zero_rows=False):
    """
    Any-to-any period usage calculation.
    Uses every consecutive pair of actual inventory count dates in the range.
    Usage = Begin Inventory + Orders Received - Ending Inventory
    Negative raw usage is preserved as a discrepancy flag rather than silently clamped.
    """
    from_date = _parse_iso_date(from_date_str)
    to_date = _parse_iso_date(to_date_str)
    if not from_date or not to_date:
        raise ValueError('Dates must use YYYY-MM-DD format.')
    if from_date > to_date:
        raise ValueError('From date must be before or equal to to date.')

    location_inventory = inventory_data.get(location, {}) or {}
    location_orders = order_data.get(location, {}) or {}
    invoice_units_lookup = _build_invoice_import_units_lookup(location, from_date, to_date)

    # All count dates within range, sorted ascending
    count_dates = sorted(
        [d for d in location_inventory.keys() if from_date_str <= d <= to_date_str]
    )

    if len(count_dates) < 2:
        return {
            'success': True,
            'rows': [],
            'periods': [],
            'location': location,
            'from_date': from_date_str,
            'to_date': to_date_str,
            'count_dates_found': count_dates,
            'total_rows': 0,
            'total_periods': 0,
            'product_summary': {},
            'message': (
                f'Found {len(count_dates)} inventory count(s) in range. '
                'Need at least 2 consecutive counts to calculate usage.'
            )
        }

    # Parse order events once
    parsed_orders = []
    for order_date_str, product_map in location_orders.items():
        parsed_date = _parse_iso_date(order_date_str)
        if parsed_date is None:
            continue
        parsed_orders.append((parsed_date, product_map if isinstance(product_map, dict) else {}))
    parsed_orders.sort(key=lambda x: x[0])

    rollup_state = _build_product_mix_rollup_maps()
    product_lookup = rollup_state['product_lookup']
    member_numbers_by_display = rollup_state['member_numbers_by_display']
    display_products = rollup_state['display_products']

    periods_meta = []
    product_period_data = {
        _normalize_product_number(product.get('Product Number', '')): []
        for product in display_products if _normalize_product_number(product.get('Product Number', ''))
    }
    rows = []

    for i in range(len(count_dates) - 1):
        period_from_str = count_dates[i]
        period_to_str = count_dates[i + 1]
        period_from = _parse_iso_date(period_from_str)
        period_to = _parse_iso_date(period_to_str)
        days_in_period = (period_to - period_from).days
        if days_in_period <= 0:
            continue

        start_snapshot = location_inventory[period_from_str]
        end_snapshot = location_inventory[period_to_str]
        periods_meta.append({'from': period_from_str, 'to': period_to_str, 'days': days_in_period})

        for product in display_products:
            product_num = _normalize_product_number(product.get('Product Number', ''))
            if not product_num:
                continue

            member_numbers = member_numbers_by_display.get(product_num, [product_num])

            begin_inv = sum(_safe_float(start_snapshot.get(member_num, 0), 0.0) for member_num in member_numbers)
            ending_inv = sum(_safe_float(end_snapshot.get(member_num, 0), 0.0) for member_num in member_numbers)

            orders_received = 0.0
            for order_date, product_map in parsed_orders:
                # Strict (from, to] window matches the weekly usage convention
                if period_from < order_date <= period_to:
                    for member_num in member_numbers:
                        member_product = product_lookup.get(member_num, product)
                        orders_received += _normalize_order_qty_to_inventory_units(
                            member_product,
                            order_date,
                            product_map.get(member_num, 0),
                            invoice_units_lookup
                        )

            raw_usage = begin_inv + orders_received - ending_inv
            usage_clamped = max(0.0, raw_usage)
            discrepancy_flag = raw_usage < -0.001  # meaningful negative, not float noise

            daily_rate = round(usage_clamped / days_in_period, 4) if days_in_period > 0 else 0.0
            product_period_data[product_num].append((usage_clamped, days_in_period, daily_rate))

            if (not include_zero_rows and _all_metrics_zero(
                begin_inv,
                orders_received,
                ending_inv,
                raw_usage,
                usage_clamped,
                daily_rate
            )):
                continue

            rows.append({
                'product_number': product_num,
                'description': product.get('Product Description', ''),
                'brand': product.get('Product Brand', ''),
                'group': product.get('Group Name', ''),
                'package_size': product.get('Product Package Size', ''),
                'member_product_numbers': member_numbers,
                'rolled_up_sub_count': max(0, len(member_numbers) - 1),
                'period_from': period_from_str,
                'period_to': period_to_str,
                'days_in_period': days_in_period,
                'beginning_inventory': round(begin_inv, 2),
                'orders_received': round(orders_received, 2),
                'ending_inventory': round(ending_inv, 2),
                'raw_usage': round(raw_usage, 2),
                'usage': round(usage_clamped, 2),
                'discrepancy_flag': discrepancy_flag,
                'discrepancy_note': (
                    f'Raw usage negative ({raw_usage:.2f}): possible unrecorded delivery or count error.'
                    if discrepancy_flag else ''
                ),
                'daily_rate': daily_rate
            })

    # Product-level summary: avg daily rate across all periods
    product_summary = {}
    for product_num, period_list in product_period_data.items():
        if not period_list:
            continue
        total_usage = sum(u for u, d, r in period_list)
        total_days = sum(d for u, d, r in period_list)
        avg_daily = round(total_usage / total_days, 4) if total_days > 0 else 0.0
        product_summary[product_num] = {
            'total_usage': round(total_usage, 2),
            'total_days': total_days,
            'avg_daily_rate': avg_daily,
            'periods_counted': len(period_list)
        }

    for row in rows:
        summary = product_summary.get(row['product_number'], {})
        row['avg_daily_rate'] = summary.get('avg_daily_rate', 0.0)

    return {
        'success': True,
        'location': location,
        'from_date': from_date_str,
        'to_date': to_date_str,
        'count_dates_found': count_dates,
        'periods': periods_meta,
        'rows': rows,
        'product_summary': product_summary,
        'total_rows': len(rows),
        'total_periods': len(periods_meta)
    }


def _find_latest_inventory_snapshot(location_name, target_date):
    """Return the latest actual inventory snapshot on or before target_date."""
    location_inventory = inventory_data.get(location_name, {}) or {}
    candidates = []

    for snapshot_date_str, snapshot in location_inventory.items():
        snapshot_date = _parse_iso_date(snapshot_date_str)
        if snapshot_date is None or snapshot_date > target_date:
            continue
        candidates.append((snapshot_date, snapshot_date_str, snapshot if isinstance(snapshot, dict) else {}))

    if not candidates:
        return None, None, {}

    candidates.sort(key=lambda item: item[0])
    latest_date, latest_date_str, latest_snapshot = candidates[-1]
    return latest_date, latest_date_str, latest_snapshot


def _build_receipts_since_snapshot(location_name, snapshot_date, target_date):
    """Return per-product received quantities strictly after snapshot_date up to target_date."""
    receipts = {}
    receipt_days = set()

    if snapshot_date is None or target_date is None or snapshot_date >= target_date:
        return receipts, {'receipt_days': 0}

    for entry in invoice_import_log:
        if str(entry.get('location', '')).strip() != location_name:
            continue

        delivery_date_str = str(entry.get('delivery_date', '')).strip()
        delivery_date = _parse_iso_date(delivery_date_str)
        if delivery_date is None:
            continue
        if not (snapshot_date < delivery_date <= target_date):
            continue

        receipt_days.add(delivery_date_str)
        products = entry.get('products', {}) or {}
        if not isinstance(products, dict):
            continue

        for product_num, qty in products.items():
            normalized_num = _normalize_product_number(product_num)
            if not normalized_num:
                continue
            receipts[normalized_num] = receipts.get(normalized_num, 0.0) + max(0.0, _safe_float(qty, 0.0))

    return receipts, {'receipt_days': len(receipt_days)}


def _build_recent_usage_rate_map(location_name, target_date, lookback_days):
    """Build per-product daily depletion rates using historical count windows with order-history fallback."""
    start_date = target_date - timedelta(days=lookback_days)
    location_inventory = inventory_data.get(location_name, {}) or {}
    location_orders = order_data.get(location_name, {}) or {}
    invoice_units_lookup = _build_invoice_import_units_lookup(location_name, start_date, target_date)

    count_dates = []
    for snapshot_date_str in location_inventory.keys():
        snapshot_date = _parse_iso_date(snapshot_date_str)
        if snapshot_date is None:
            continue
        if start_date <= snapshot_date <= target_date:
            count_dates.append((snapshot_date, snapshot_date_str))
    count_dates.sort(key=lambda item: item[0])

    parsed_orders = []
    for order_date_str, product_map in location_orders.items():
        order_date = _parse_iso_date(order_date_str)
        if order_date is None:
            continue
        if order_date < start_date or order_date > target_date:
            continue
        parsed_orders.append((order_date, product_map if isinstance(product_map, dict) else {}))
    parsed_orders.sort(key=lambda item: item[0])

    rollup_state = _build_product_mix_rollup_maps()
    product_lookup = rollup_state['product_lookup']
    member_numbers_by_display = rollup_state['member_numbers_by_display']
    display_products = rollup_state['display_products']

    stats = {
        _normalize_product_number(product.get('Product Number', '')): {
            'avg_daily_rate': 0.0,
            'total_usage': 0.0,
            'total_days': 0,
            'periods_counted': 0,
            'usage_source': 'none'
        }
        for product in display_products if _normalize_product_number(product.get('Product Number', ''))
    }

    for idx in range(len(count_dates) - 1):
        period_from, period_from_str = count_dates[idx]
        period_to, period_to_str = count_dates[idx + 1]
        days_in_period = (period_to - period_from).days
        if days_in_period <= 0:
            continue

        start_snapshot = location_inventory.get(period_from_str, {}) or {}
        end_snapshot = location_inventory.get(period_to_str, {}) or {}

        for product in display_products:
            product_num = _normalize_product_number(product.get('Product Number', ''))
            if not product_num:
                continue

            member_numbers = member_numbers_by_display.get(product_num, [product_num])

            begin_inv = sum(_safe_float(start_snapshot.get(member_num, 0), 0.0) for member_num in member_numbers)
            ending_inv = sum(_safe_float(end_snapshot.get(member_num, 0), 0.0) for member_num in member_numbers)

            orders_received = 0.0
            for order_date, product_map in parsed_orders:
                if period_from < order_date <= period_to:
                    for member_num in member_numbers:
                        member_product = product_lookup.get(member_num, product)
                        orders_received += _normalize_order_qty_to_inventory_units(
                            member_product,
                            order_date,
                            product_map.get(member_num, 0),
                            invoice_units_lookup
                        )

            raw_usage = begin_inv + orders_received - ending_inv
            usage_clamped = max(0.0, raw_usage)
            product_stats = stats[product_num]
            product_stats['total_usage'] += usage_clamped
            product_stats['total_days'] += days_in_period
            product_stats['periods_counted'] += 1

    order_days_in_window = len({order_date.isoformat() for order_date, _ in parsed_orders})

    for product in display_products:
        product_num = _normalize_product_number(product.get('Product Number', ''))
        if not product_num:
            continue

        member_numbers = member_numbers_by_display.get(product_num, [product_num])

        product_stats = stats[product_num]
        if product_stats['total_days'] > 0:
            product_stats['avg_daily_rate'] = round(product_stats['total_usage'] / product_stats['total_days'], 4)
            product_stats['usage_source'] = 'historical_counts'
            continue

        fallback_total = 0.0
        for order_date, product_map in parsed_orders:
            for member_num in member_numbers:
                member_product = product_lookup.get(member_num, product)
                fallback_total += _normalize_order_qty_to_inventory_units(
                    member_product,
                    order_date,
                    product_map.get(member_num, 0),
                    invoice_units_lookup
                )

        if fallback_total > 0 and lookback_days > 0:
            product_stats['total_usage'] = round(fallback_total, 4)
            product_stats['total_days'] = lookback_days
            product_stats['periods_counted'] = 0
            product_stats['avg_daily_rate'] = round(fallback_total / lookback_days, 4)
            product_stats['usage_source'] = 'order_history_fallback'

    return stats, {
        'count_windows_used': max(0, len(count_dates) - 1),
        'count_dates_found': [date_str for _date_obj, date_str in count_dates],
        'order_days_in_window': order_days_in_window
    }


def _build_expected_on_hand_report(location_name, target_date, lookback_days, include_zero_rows=False):
    """Build a book-inventory-first expected on-hand report for a location/date."""
    snapshot_date, snapshot_date_str, start_snapshot = _find_latest_inventory_snapshot(location_name, target_date)
    if snapshot_date is None:
        raise ValueError(f'No inventory count found on or before {target_date.isoformat()} for {location_name}.')

    actual_date_str = target_date.isoformat()
    location_inventory = inventory_data.get(location_name, {}) or {}
    actual_snapshot = location_inventory.get(actual_date_str) if actual_date_str in location_inventory else None
    actual_available = isinstance(actual_snapshot, dict)
    actual_snapshot = actual_snapshot if actual_available else {}

    receipts_map, receipts_meta = _build_receipts_since_snapshot(location_name, snapshot_date, target_date)
    usage_rate_map, usage_meta = _build_recent_usage_rate_map(location_name, target_date, lookback_days)
    rollup_state = _build_product_mix_rollup_maps()
    member_numbers_by_display = rollup_state['member_numbers_by_display']
    display_products = rollup_state['display_products']

    days_since_count = max(0, (target_date - snapshot_date).days)
    rows = []
    expected_total = 0.0
    actual_total = 0.0
    abs_variance_total = 0.0

    for product in display_products:
        product_num = _normalize_product_number(product.get('Product Number', ''))
        if not product_num:
            continue

        member_numbers = member_numbers_by_display.get(product_num, [product_num])

        starting_inventory = sum(_safe_float(start_snapshot.get(member_num, 0), 0.0) for member_num in member_numbers)
        receipts_since_count = sum(_safe_float(receipts_map.get(member_num, 0), 0.0) for member_num in member_numbers)
        usage_stats = usage_rate_map.get(product_num, {}) or {}
        avg_daily_rate = _safe_float(usage_stats.get('avg_daily_rate', 0), 0.0)
        estimated_depletion = round(avg_daily_rate * days_since_count, 2)
        expected_on_hand = round(max(0.0, starting_inventory + receipts_since_count - estimated_depletion), 2)
        actual_qty = round(sum(_safe_float(actual_snapshot.get(member_num, 0), 0.0) for member_num in member_numbers), 2) if actual_available else None

        if (not include_zero_rows and starting_inventory <= 0 and receipts_since_count <= 0 and estimated_depletion <= 0 and expected_on_hand <= 0 and (actual_qty is None or actual_qty <= 0)):
            continue

        variance = None
        variance_pct = None
        status = 'estimate-only'
        if actual_qty is not None:
            variance = round(actual_qty - expected_on_hand, 2)
            if expected_on_hand > 0:
                variance_pct = round((variance / expected_on_hand) * 100.0, 1)
            if abs(variance) < 0.01:
                status = 'balanced'
            elif variance > 0:
                status = 'overstock'
            else:
                status = 'shortage'
            actual_total += actual_qty
            abs_variance_total += abs(variance)

        expected_total += expected_on_hand
        rows.append({
            'product_number': product_num,
            'description': product.get('Product Description', ''),
            'brand': product.get('Product Brand', ''),
            'group': product.get('Group Name', ''),
            'package_size': product.get('Product Package Size', ''),
            'member_product_numbers': member_numbers,
            'rolled_up_sub_count': max(0, len(member_numbers) - 1),
            'starting_inventory': round(starting_inventory, 2),
            'receipts_since_count': round(receipts_since_count, 2),
            'avg_daily_depletion': round(avg_daily_rate, 4),
            'estimated_depletion': estimated_depletion,
            'expected_on_hand': expected_on_hand,
            'actual_qty': actual_qty,
            'variance': variance,
            'variance_pct': variance_pct,
            'status': status,
            'usage_source': usage_stats.get('usage_source', 'none'),
            'periods_counted': int(usage_stats.get('periods_counted', 0) or 0)
        })

    total_variance = round(actual_total - expected_total, 2) if actual_available else None
    accuracy_pct = None
    if actual_available and expected_total > 0:
        accuracy_pct = round(max(0.0, 100.0 - ((abs_variance_total / expected_total) * 100.0)), 1)

    return {
        'success': True,
        'location': location_name,
        'date': actual_date_str,
        'lookback_days': lookback_days,
        'calculation_method': 'last actual count + receipts since count - estimated depletion',
        'starting_snapshot_date': snapshot_date_str,
        'days_since_count': days_since_count,
        'actual_snapshot_available': actual_available,
        'actual_snapshot_date': actual_date_str if actual_available else None,
        'summary': {
            'expected_total': round(expected_total, 2),
            'actual_total': round(actual_total, 2) if actual_available else None,
            'variance_total': total_variance,
            'accuracy_pct': accuracy_pct,
            'products_compared': len(rows),
            'count_windows_used': usage_meta.get('count_windows_used', 0),
            'order_days_in_window': usage_meta.get('order_days_in_window', 0),
            'receipt_days_since_count': receipts_meta.get('receipt_days', 0)
        },
        'rows': rows
    }


def _build_predicted_demand_map(location_name, target_date, lookback_days):
    """Build per-product predicted demand for a location/date using recent order behavior."""
    start_date = target_date - timedelta(days=lookback_days)
    target_weekday = target_date.weekday()
    location_orders = order_data.get(location_name, {})
    product_order_history = {}
    window_order_dates = set()

    for order_date_str, product_map in location_orders.items():
        try:
            order_date = datetime.strptime(order_date_str, '%Y-%m-%d').date()
        except Exception:
            continue

        if order_date < start_date or order_date > target_date:
            continue

        window_order_dates.add(order_date_str)

        for product_num, qty in product_map.items():
            try:
                qty_val = float(qty)
            except (ValueError, TypeError):
                qty_val = 0.0

            product_order_history.setdefault(str(product_num), []).append({
                'date': order_date,
                'qty': max(0.0, qty_val)
            })

    predicted = {}

    for product in products_list:
        product_num = str(product.get('Product Number', '')).strip()
        if not product_num:
            continue

        events = product_order_history.get(product_num, [])
        events.sort(key=lambda x: x['date'])
        quantities = [e['qty'] for e in events if e['qty'] > 0]

        if quantities:
            recent = quantities[-8:]
            weights = list(range(1, len(recent) + 1))
            weighted_sum = sum(q * w for q, w in zip(recent, weights))
            baseline = weighted_sum / sum(weights)

            weekday_quantities = [
                e['qty'] for e in events
                if e['qty'] > 0 and e['date'].weekday() == target_weekday
            ]

            if len(weekday_quantities) >= 2:
                overall_avg = sum(quantities) / len(quantities)
                weekday_avg = sum(weekday_quantities) / len(weekday_quantities)
                dow_factor = (weekday_avg / overall_avg) if overall_avg > 0 else 1.0
                dow_factor = max(0.7, min(1.4, dow_factor))
            else:
                dow_factor = 1.0

            predicted_val = round(max(0.0, baseline * dow_factor), 2)
        else:
            predicted_val = 0.0

        predicted[product_num] = predicted_val

    return predicted, {
        'order_days_in_window': len(window_order_dates)
    }


# API Endpoints
@app.route('/')
def index():
    return render_template_string(HTML_TEMPLATE)


@app.route('/api/products', methods=['GET'])
def get_products():
    """Get all products"""
    print(f"API /api/products called - returning {len(products_list)} products")
    return jsonify(products_list)


@app.route('/api/inventory/<location>/<date>', methods=['GET'])
def get_inventory(location, date):
    """Get inventory for a specific location and date"""
    print(f"GET inventory request - Location: {location}, Date: {date}")
    print(f"Available locations: {list(inventory_data.keys())}")
    if location in inventory_data:
        print(f"Dates for {location}: {list(inventory_data[location].keys())}")
    
    if location in inventory_data and date in inventory_data[location]:
        item_count = len(inventory_data[location][date])
        print(f"Found inventory: {item_count} items")
        return jsonify(inventory_data[location][date])
    
    print(f"No inventory found for {location} on {date}")
    return jsonify({})


@app.route('/api/inventory/save', methods=['POST'])
def save_inventory():
    """Save inventory data"""
    data = request.json
    location = data.get('location')
    date = data.get('date')
    inventory = data.get('inventory')
    
    if location not in inventory_data:
        inventory_data[location] = {}
    
    inventory_data[location][date] = inventory
    save_inventory_database()
    
    return jsonify({'success': True, 'message': 'Inventory saved successfully'})


@app.route('/api/inventory/list', methods=['GET'])
def list_inventories():
    """List all saved inventories"""
    result = []
    for location in inventory_data:
        for date in inventory_data[location]:
            result.append({
                'location': location,
                'date': date,
                'item_count': len(inventory_data[location][date])
            })
    return jsonify(result)


@app.route('/api/inventory/delete', methods=['POST'])
def delete_inventory():
    """Delete an inventory"""
    data = request.json
    location = data.get('location')
    date = data.get('date')
    
    if location in inventory_data and date in inventory_data[location]:
        del inventory_data[location][date]
        save_inventory_database()
        return jsonify({'success': True, 'message': 'Inventory deleted successfully'})
    
    return jsonify({'success': False, 'message': 'Inventory not found'})


@app.route('/api/inventory/export/<location>/<date>', methods=['GET'])
def export_inventory(location, date):
    """Export inventory to CSV"""
    if location in inventory_data and date in inventory_data[location]:
        data = inventory_data[location][date]
        
        # Create DataFrame
        rows = []
        for product_num, quantity in data.items():
            product = next((p for p in products_list if str(p['Product Number']) == product_num), None)
            if product:
                rows.append({
                    'Product Number': product_num,
                    'Product Description': product['Product Description'],
                    'Product Brand': product['Product Brand'],
                    'Product Package Size': product['Product Package Size'],
                    'Quantity': quantity
                })
        
        df = pd.DataFrame(rows)
        
        # Save to exports folder
        filename = f'inventory_{location}_{date}.csv'
        filepath = os.path.join(export_dir, filename)
        df.to_csv(filepath, index=False)
        
        return send_file(filepath, as_attachment=True, download_name=filename)
    
    return jsonify({'success': False, 'message': 'Inventory not found'})


@app.route('/api/reports/summary', methods=['GET'])
def get_summary():
    """Get summary report"""
    summary = {}
    for location in inventory_data:
        summary[location] = {
            'total_inventories': len(inventory_data[location]),
            'dates': list(inventory_data[location].keys())
        }
    return jsonify(summary)


@app.route('/api/reports/product-activity', methods=['GET'])
def get_product_activity():
    """Get product activity report showing inventory and order frequency by product"""
    try:
        start_date = request.args.get('start_date')
        end_date = request.args.get('end_date')
        location = request.args.get('location', 'all')
        include_zero_rows = _parse_bool_value(request.args.get('include_zero_rows'), default=False)
        
        if not start_date or not end_date:
            return jsonify({'success': False, 'message': 'Start date and end date are required'})
        
        rollup_state = _build_product_mix_rollup_maps()
        product_lookup = rollup_state['product_lookup']
        child_to_parent = rollup_state['child_to_parent']
        member_numbers_by_display = rollup_state['member_numbers_by_display']
        display_products = rollup_state['display_products']

        # Track activity per rolled display product
        product_activity = {}

        # Process only the requested locations and prepare invoice unit lookups used for order normalization.
        locations_to_check = [location] if location != 'all' else inventory_data.keys()
        start_date_obj = _parse_iso_date(start_date)
        end_date_obj = _parse_iso_date(end_date)
        invoice_units_lookup_by_location = {}
        if start_date_obj and end_date_obj:
            for loc in locations_to_check:
                invoice_units_lookup_by_location[loc] = _build_invoice_import_units_lookup(
                    loc,
                    start_date_obj,
                    end_date_obj
                )
        
        # Process inventory data
        
        for loc in locations_to_check:
            if loc not in inventory_data:
                continue
                
            for inv_date, inventory in inventory_data[loc].items():
                # Check if date is in range
                if start_date <= inv_date <= end_date:
                    for product_num, quantity in inventory.items():
                        normalized_num = _normalize_product_number(product_num)
                        if not normalized_num:
                            continue

                        display_num = child_to_parent.get(normalized_num, normalized_num)
                        activity = product_activity.setdefault(display_num, {
                            'inventory_dates': {},
                            'order_dates': {}
                        })

                        event_key = f'{inv_date}|{loc}'
                        inventory_event = activity['inventory_dates'].setdefault(event_key, {
                            'date': inv_date,
                            'location': loc,
                            'quantity': 0.0
                        })
                        inventory_event['quantity'] += _safe_float(quantity, 0.0)
        
        # Process order data
        for loc in locations_to_check:
            if loc not in order_data:
                continue
                
            for order_date, orders in order_data[loc].items():
                # Check if date is in range
                if start_date <= order_date <= end_date:
                    for product_num, quantity in orders.items():
                        normalized_num = _normalize_product_number(product_num)
                        if not normalized_num:
                            continue

                        display_num = child_to_parent.get(normalized_num, normalized_num)
                        activity = product_activity.setdefault(display_num, {
                            'inventory_dates': {},
                            'order_dates': {}
                        })

                        order_date_obj = _parse_iso_date(order_date)
                        member_product = product_lookup.get(normalized_num)
                        normalized_qty = _normalize_order_qty_to_inventory_units(
                            member_product or {'Product Package Size': '', 'Case Count Type': 'No'},
                            order_date_obj,
                            quantity,
                            invoice_units_lookup_by_location.get(loc)
                        ) if order_date_obj else _safe_float(quantity, 0.0)

                        event_key = f'{order_date}|{loc}'
                        order_event = activity['order_dates'].setdefault(event_key, {
                            'date': order_date,
                            'location': loc,
                            'quantity': 0.0
                        })
                        order_event['quantity'] += normalized_qty
        # Enrich with product details - maintain CSV order by iterating through rolled display products
        result = []
        for product in display_products:
            product_num = _normalize_product_number(product.get('Product Number', ''))
            if product_num in product_activity:
                activity = product_activity[product_num]
                member_numbers = member_numbers_by_display.get(product_num, [product_num])
                rolled_up_sub_count = max(0, len(member_numbers) - 1)
                inventory_dates = sorted(activity['inventory_dates'].values(), key=lambda x: (x['date'], x['location']))
                order_dates = sorted(activity['order_dates'].values(), key=lambda x: (x['date'], x['location']))
                
                # Calculate usage: Beginning Inventory + Total Orders - Ending Inventory
                beginning_inventory = 0
                ending_inventory = 0
                total_orders = 0
                
                # Find beginning inventory (earliest date)
                if inventory_dates:
                    beginning_inventory = inventory_dates[0]['quantity'] or 0
                    ending_inventory = inventory_dates[-1]['quantity'] or 0

                beginning_inventory_meta = None
                ending_inventory_meta = None
                if inventory_dates and rolled_up_sub_count == 0:
                    beginning_inventory_meta = {
                        'date': inventory_dates[0]['date'],
                        'location': inventory_dates[0]['location']
                    }
                    ending_inventory_meta = {
                        'date': inventory_dates[-1]['date'],
                        'location': inventory_dates[-1]['location']
                    }

                case_pack = _parse_case_pack_multiplier(product.get('Product Package Size', ''))
                case_count_type = str(product.get('Case Count Type', 'No')).upper()
                if case_count_type == 'YES':
                    case_pack = 1
                
                # Sum all already-normalized rolled-up orders
                if order_dates:
                    total_orders = round(sum(_safe_float(order_event.get('quantity', 0), 0.0) for order_event in order_dates), 2)

                total_orders_meta = None
                if len(order_dates) == 1 and rolled_up_sub_count == 0:
                    total_orders_meta = {
                        'date': order_dates[0]['date'],
                        'location': order_dates[0]['location']
                    }
                
                usage_value = round(beginning_inventory + total_orders - ending_inventory, 2)
                cases_required = round(usage_value / case_pack, 2) if case_pack > 0 else 0
                inventory_count = len(inventory_dates)
                order_count = len(order_dates)

                if (not include_zero_rows and _all_metrics_zero(
                    inventory_count,
                    order_count,
                    beginning_inventory,
                    ending_inventory,
                    total_orders,
                    usage_value,
                    cases_required
                )):
                    continue
                
                result.append({
                    'product_number': product_num,
                    'description': product.get('Product Description', ''),
                    'brand': product.get('Product Brand', ''),
                    'package_size': product.get('Product Package Size', ''),
                    'group': product.get('Group Name', ''),
                    'case_count_type': product.get('Case Count Type', 'No'),
                    'member_product_numbers': member_numbers,
                    'rolled_up_sub_count': rolled_up_sub_count,
                    'inventory_count': inventory_count,
                    'order_count': order_count,
                    'total_activity': inventory_count + order_count,
                    'inventory_dates': inventory_dates,
                    'order_dates': order_dates,
                    'beginning_inventory': beginning_inventory,
                    'beginning_inventory_meta': beginning_inventory_meta,
                    'ending_inventory': ending_inventory,
                    'ending_inventory_meta': ending_inventory_meta,
                    'total_orders': total_orders,
                    'total_orders_meta': total_orders_meta,
                    'usage': usage_value,
                    'cases_required': cases_required
                })
        
        return jsonify({
            'success': True,
            'products': result,
            'total_products': len(result),
            'date_range': {'start': start_date, 'end': end_date},
            'location': location
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/reports/product-activity/update-cell', methods=['POST'])
def update_product_activity_cell():
    """Update one inventory/order quantity cell from the Product Activity report."""
    try:
        data = request.json or {}
        product_num = str(data.get('product_number', '')).strip()
        location = str(data.get('location', '')).strip()
        date = str(data.get('date', '')).strip()
        source_type = str(data.get('source_type', '')).strip().lower()
        quantity_raw = data.get('quantity', 0)

        if not product_num:
            return jsonify({'success': False, 'message': 'Product number is required'})
        if not location:
            return jsonify({'success': False, 'message': 'Location is required'})
        if not date:
            return jsonify({'success': False, 'message': 'Date is required'})
        if source_type not in ['inventory', 'order']:
            return jsonify({'success': False, 'message': 'source_type must be inventory or order'})

        product_exists = any(str(p.get('Product Number', '')).strip() == product_num for p in products_list)
        if not product_exists:
            return jsonify({'success': False, 'message': f'Product {product_num} was not found in product list'})

        try:
            quantity = float(quantity_raw)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': 'Quantity must be a valid number'})

        if quantity < 0:
            return jsonify({'success': False, 'message': 'Quantity cannot be negative'})

        target_db = inventory_data if source_type == 'inventory' else order_data
        if location not in target_db:
            target_db[location] = {}
        if date not in target_db[location]:
            target_db[location][date] = {}

        if quantity == 0:
            target_db[location][date].pop(product_num, None)
            if not target_db[location][date]:
                del target_db[location][date]
        else:
            target_db[location][date][product_num] = quantity

        if source_type == 'inventory':
            save_inventory_database()
        else:
            save_orders_database()

        return jsonify({
            'success': True,
            'message': f'{source_type.title()} updated successfully',
            'product_number': product_num,
            'location': location,
            'date': date,
            'source_type': source_type,
            'quantity': quantity
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/products/update-package-size', methods=['POST'])
def update_product_package_size():
    """Update only package size to avoid overwriting other product fields."""
    try:
        data = request.json or {}
        product_num = str(data.get('product_number', '')).strip()
        package_size = str(data.get('package_size', '')).strip()

        if not product_num:
            return jsonify({'success': False, 'message': 'Product number is required'})
        if not package_size:
            return jsonify({'success': False, 'message': 'Package size is required'})

        for product in products_list:
            if str(product.get('Product Number', '')).strip() == product_num:
                product['Product Package Size'] = package_size
                if save_products_to_csv():
                    return jsonify({'success': True, 'message': 'Package size updated successfully'})
                return jsonify({'success': False, 'message': 'Error saving product data'})

        return jsonify({'success': False, 'message': 'Product not found'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/reports/price-fluctuations', methods=['GET'])
def get_price_fluctuations_report():
    """Detect irregular jumps in invoice unit prices by product and location."""
    try:
        location = request.args.get('location', 'all').strip()
        start_date_str = request.args.get('start_date', '').strip()
        end_date_str = request.args.get('end_date', '').strip()
        jump_threshold_pct = float(request.args.get('jump_threshold_pct', 20) or 20)

        if jump_threshold_pct < 1:
            jump_threshold_pct = 1

        start_date = None
        end_date = None
        if start_date_str:
            start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date()
        if end_date_str:
            end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date()

        product_lookup = {str(p.get('Product Number', '')): p for p in products_list}

        grouped_points = {}
        analyzed_price_points = 0

        for entry in invoice_import_log:
            entry_location = str(entry.get('location', '')).strip()
            if location != 'all' and entry_location != location:
                continue

            entry_delivery_date_str = str(entry.get('delivery_date', '')).strip()
            if not entry_delivery_date_str:
                continue

            try:
                entry_date = datetime.strptime(entry_delivery_date_str, '%Y-%m-%d').date()
            except Exception:
                continue

            if start_date and entry_date < start_date:
                continue
            if end_date and entry_date > end_date:
                continue

            product_prices = entry.get('product_prices', {}) or {}
            if not isinstance(product_prices, dict):
                continue

            for product_num, raw_price in product_prices.items():
                try:
                    price_val = float(raw_price)
                except (ValueError, TypeError):
                    continue

                if price_val <= 0:
                    continue

                analyzed_price_points += 1
                key = (entry_location, str(product_num))
                grouped_points.setdefault(key, []).append({
                    'date': entry_delivery_date_str,
                    'date_obj': entry_date,
                    'price': round(price_val, 4),
                    'import_id': entry.get('import_id', ''),
                    'source': 'invoice'
                })

        for entry in order_price_log:
            entry_location = str(entry.get('location', '')).strip()
            if location != 'all' and entry_location != location:
                continue

            entry_order_date_str = str(entry.get('order_date', '')).strip()
            if not entry_order_date_str:
                continue

            try:
                entry_date = datetime.strptime(entry_order_date_str, '%Y-%m-%d').date()
            except Exception:
                continue

            if start_date and entry_date < start_date:
                continue
            if end_date and entry_date > end_date:
                continue

            product_prices = entry.get('product_prices', {}) or {}
            if not isinstance(product_prices, dict):
                continue

            for product_num, raw_price in product_prices.items():
                try:
                    price_val = float(raw_price)
                except (ValueError, TypeError):
                    continue

                if price_val <= 0:
                    continue

                analyzed_price_points += 1
                key = (entry_location, str(product_num))
                grouped_points.setdefault(key, []).append({
                    'date': entry_order_date_str,
                    'date_obj': entry_date,
                    'price': round(price_val, 4),
                    'import_id': entry.get('entry_id', ''),
                    'source': 'order_csv'
                })

        fluctuation_events = []
        for (entry_location, product_num), points in grouped_points.items():
            points.sort(key=lambda x: x['date_obj'])
            for idx in range(1, len(points)):
                previous = points[idx - 1]
                current = points[idx]

                prev_price = float(previous['price'])
                curr_price = float(current['price'])
                if prev_price <= 0:
                    continue

                pct_change = ((curr_price - prev_price) / prev_price) * 100.0
                abs_pct_change = abs(pct_change)
                if abs_pct_change < jump_threshold_pct:
                    continue

                if abs_pct_change >= 40:
                    severity = 'critical'
                elif abs_pct_change >= 25:
                    severity = 'high'
                else:
                    severity = 'medium'

                product = product_lookup.get(product_num, {})
                fluctuation_events.append({
                    'location': entry_location,
                    'product_number': product_num,
                    'description': product.get('Product Description', ''),
                    'group': product.get('Group Name', ''),
                    'from_date': previous['date'],
                    'to_date': current['date'],
                    'from_price': round(prev_price, 4),
                    'to_price': round(curr_price, 4),
                    'pct_change': round(pct_change, 2),
                    'direction': 'increase' if pct_change > 0 else 'decrease',
                    'severity': severity,
                    'from_import_id': previous.get('import_id', ''),
                    'to_import_id': current.get('import_id', ''),
                    'from_source': previous.get('source', ''),
                    'to_source': current.get('source', '')
                })

        fluctuation_events.sort(key=lambda x: abs(x['pct_change']), reverse=True)
        products_with_jumps = len({(row['location'], row['product_number']) for row in fluctuation_events})

        return jsonify({
            'success': True,
            'location': location,
            'start_date': start_date_str or None,
            'end_date': end_date_str or None,
            'jump_threshold_pct': jump_threshold_pct,
            'analyzed_price_points': analyzed_price_points,
            'products_with_jumps': products_with_jumps,
            'total_irregular_jumps': len(fluctuation_events),
            'events': fluctuation_events
        })
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid date or threshold format.'}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/reports/weekly-usage', methods=['GET'])
def get_weekly_usage_report():
    """Generate weekly usage + cash-control metrics in canonical product-list order."""
    try:
        location = (request.args.get('location') or '').strip()
        start_date = (request.args.get('start_date') or '').strip()
        end_date = (request.args.get('end_date') or '').strip()
        include_zero_rows = _parse_bool_value(request.args.get('include_zero_rows'), default=False)

        if not location:
            return jsonify({'success': False, 'message': 'Location is required.'}), 400
        if not start_date or not end_date:
            return jsonify({'success': False, 'message': 'Start date and end date are required.'}), 400

        report = build_weekly_usage_report(location, start_date, end_date, include_zero_rows=include_zero_rows)
        report['success'] = True
        return jsonify(report)
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/reports/weekly-usage/export', methods=['GET'])
def export_weekly_usage_report_csv():
    """Export weekly usage report as CSV in canonical product-list order."""
    try:
        location = (request.args.get('location') or '').strip()
        start_date = (request.args.get('start_date') or '').strip()
        end_date = (request.args.get('end_date') or '').strip()
        include_zero_rows = _parse_bool_value(request.args.get('include_zero_rows'), default=False)

        if not location:
            return jsonify({'success': False, 'message': 'Location is required.'}), 400
        if not start_date or not end_date:
            return jsonify({'success': False, 'message': 'Start date and end date are required.'}), 400

        report = build_weekly_usage_report(location, start_date, end_date, include_zero_rows=include_zero_rows)
        rows = report.get('rows', [])
        export_columns = [
            'product_number', 'description', 'brand', 'group', 'package_size', 'case_count_type',
            'member_product_numbers', 'rolled_up_sub_count', 'window_start', 'window_end',
            'start_snapshot_date', 'end_snapshot_date', 'start_snapshot_offset_days', 'end_snapshot_offset_days',
            'beginning_inventory', 'total_orders', 'ending_inventory', 'usage',
            'avg_8day_usage_4w', 'avg_daily_usage_4w', 'velocity_band', 'days_of_supply',
            'target_days_of_supply', 'reorder_point', 'target_stock', 'on_order_qty',
            'suggested_order_qty', 'do_not_order', 'unit_cost', 'on_hand_value',
            'excess_qty', 'excess_value'
        ]

        if rows:
            df = pd.DataFrame(rows)
            df = df.reindex(columns=export_columns)
        else:
            df = pd.DataFrame(columns=export_columns)

        output = io.StringIO()
        df.to_csv(output, index=False)
        output.seek(0)

        filename = f"weekly_usage_{location}_{start_date}_to_{end_date}.csv"
        return send_file(
            io.BytesIO(output.getvalue().encode('utf-8')),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/reports/period-usage', methods=['POST'])
def get_period_usage_report():
    """Generate period usage report between inventory count dates."""
    try:
        data = request.get_json(silent=True) or {}
        location = (data.get('location') or '').strip()
        from_date = (data.get('from_date') or '').strip()
        to_date = (data.get('to_date') or '').strip()
        include_zero_rows = _parse_bool_value(data.get('include_zero_rows'), default=False)

        if not location:
            return jsonify({'success': False, 'message': 'Location is required.'}), 400
        if not from_date or not to_date:
            return jsonify({'success': False, 'message': 'From date and to date are required.'}), 400

        report = build_period_usage_report(location, from_date, to_date, include_zero_rows=include_zero_rows)
        report['success'] = True
        return jsonify(report)
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/reports/period-usage/export', methods=['POST'])
def export_period_usage_report_csv():
    """Export period usage report as CSV."""
    try:
        data = request.get_json(silent=True) or {}
        location = (data.get('location') or '').strip()
        from_date = (data.get('from_date') or '').strip()
        to_date = (data.get('to_date') or '').strip()
        include_zero_rows = _parse_bool_value(data.get('include_zero_rows'), default=False)

        if not location:
            return jsonify({'success': False, 'message': 'Location is required.'}), 400
        if not from_date or not to_date:
            return jsonify({'success': False, 'message': 'From date and to date are required.'}), 400

        report = build_period_usage_report(location, from_date, to_date, include_zero_rows=include_zero_rows)
        rows = report.get('rows', [])
        export_columns = [
            'product_number', 'description', 'brand', 'group', 'package_size',
            'period_from', 'period_to', 'days_in_period', 'beginning_inventory',
            'orders_received', 'ending_inventory', 'raw_usage', 'usage',
            'daily_rate', 'avg_daily_rate', 'discrepancy_flag', 'discrepancy_note',
            'member_product_numbers', 'rolled_up_sub_count'
        ]

        if rows:
            df = pd.DataFrame(rows)
            df = df.reindex(columns=export_columns)
        else:
            df = pd.DataFrame(columns=export_columns)

        output = io.StringIO()
        df.to_csv(output, index=False)
        output.seek(0)

        filename = f"period_usage_{location}_{from_date}_to_{to_date}.csv"
        return send_file(
            io.BytesIO(output.getvalue().encode('utf-8')),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )
    except ValueError as e:
        return jsonify({'success': False, 'message': str(e)}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/products/history', methods=['GET'])
def get_product_history():
    """Get product list backup history"""
    try:
        product_backup_dir = os.path.join(backup_dir, 'product_lists')
        if os.path.exists(product_backup_dir):
            files = [f for f in os.listdir(product_backup_dir) if f.endswith('.json')]
            files.sort(reverse=True)
            return jsonify({'success': True, 'files': files})
        return jsonify({'success': True, 'files': []})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/products/reorder', methods=['POST'])
def reorder_products():
    """Reorder products based on drag-and-drop"""
    try:
        global products_list
        data = request.json
        product_order = data.get('product_order', [])
        
        if not product_order:
            return jsonify({'success': False, 'message': 'No product order provided'})
        
        # Create new ordered list
        new_products_list = []
        for product_num in product_order:
            product = next((p for p in products_list if str(p['Product Number']) == str(product_num)), None)
            if product:
                new_products_list.append(product)
        
        # Update global list - this maintains the new order
        products_list = new_products_list
        print(f"✓ Reordered products list: {len(products_list)} products")
        
        # Save to CSV (will persist the new order)
        if save_products_to_csv():
            return jsonify({'success': True, 'message': 'Product order saved successfully'})
        else:
            return jsonify({'success': False, 'message': 'Error saving product order'})
    except Exception as e:
        print(f"Error reordering products: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/products/upload', methods=['POST'])
def upload_products():
    """Upload a CSV file to replace product list"""
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'message': 'No file provided'})
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({'success': False, 'message': 'No file selected'})
        
        if not file.filename.endswith('.csv'):
            return jsonify({'success': False, 'message': 'Only CSV files are allowed'})
        
        # Read and validate CSV before saving
        df = pd.read_csv(file)
        
        # Check for required columns
        required_columns = ['Product Number', 'Product Description', 'Product Brand', 'Product Package Size', 'Group Name']
        missing_columns = [col for col in required_columns if col not in df.columns]
        
        if missing_columns:
            return jsonify({
                'success': False, 
                'message': f'CSV is missing required columns: {", ".join(missing_columns)}. Found columns: {", ".join(df.columns)}. This appears to be an inventory CSV, not a product list CSV.'
            })
        
        # Save uploaded file
        upload_path = os.path.join(base_dir, 'Update - Sept 13th.csv')
        
        # Backup existing file first
        if os.path.exists(upload_path):
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            backup_path = os.path.join(backup_dir, f'Update_Sept_13th_backup_{timestamp}.csv')
            os.rename(upload_path, backup_path)
        
        # Save new file
        file.save(upload_path)
        
        # Reload products
        load_products()
        
        return jsonify({'success': True, 'message': 'Product list uploaded successfully', 
                       'product_count': len(products_list)})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/products/unassigned-review', methods=['GET'])
def get_unassigned_review_items():
    """Return Unassigned items and valid parent candidates for sub assignment."""
    try:
        items = [product for product in products_list if _is_unassigned_product(product)]
        parent_candidates = _list_sub_parent_candidates()

        return jsonify({
            'success': True,
            'items': items,
            'parent_candidates': parent_candidates,
            'total_items': len(items)
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/products/add', methods=['POST'])
def add_product():
    """Add a new product to the list."""
    try:
        data = request.json or {}
        product_num = _normalize_product_number(data.get('product_number', ''))
        description = str(data.get('description', '') or '').strip()

        if not product_num:
            return jsonify({'success': False, 'message': 'Product Number is required'})
        if not description:
            return jsonify({'success': False, 'message': 'Description is required'})
        if _find_product(product_num) is not None:
            return jsonify({'success': False, 'message': 'A product with that number already exists'})

        new_product = {
            'Product Number': product_num,
            'Product Description': description,
            'Product Brand': str(data.get('brand', '') or '').strip(),
            'Product Package Size': str(data.get('package_size', '') or '').strip(),
            'Group Name': _normalize_group_name(data.get('group_name', 'OTHER')),
            'Case Count Type': str(data.get('case_count_type', 'No') or 'No').strip() or 'No',
            'Sub Parent Product Number': ''
        }

        insert_position = data.get('insert_position')
        if isinstance(insert_position, int) and insert_position > 0:
            insert_index = min(insert_position - 1, len(products_list))
            products_list.insert(insert_index, new_product)
        else:
            products_list.append(new_product)

        if save_products_to_csv():
            return jsonify({'success': True, 'message': 'Product added successfully'})
        return jsonify({'success': False, 'message': 'Error saving product'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/products/update', methods=['POST'])
def update_product():
    """Update an existing product, including category and optional sub-parent linkage."""
    try:
        data = request.json or {}
        product_num = _normalize_product_number(data.get('product_number', ''))

        if not product_num:
            return jsonify({'success': False, 'message': 'Product number is required'})

        product = _find_product(product_num)
        if product is None:
            return jsonify({'success': False, 'message': 'Product not found'})

        group_name = _normalize_group_name(data.get('group_name', product.get('Group Name', 'OTHER')))
        sub_parent_product_number = data.get('sub_parent_product_number', product.get('Sub Parent Product Number', ''))

        if group_name.strip().upper() == SUB_GROUP_NAME.upper():
            is_valid, message, normalized_parent_num = _validate_sub_parent_assignment(product_num, sub_parent_product_number)
            if not is_valid:
                return jsonify({'success': False, 'message': message})
            product['Sub Parent Product Number'] = normalized_parent_num
            product['Group Name'] = SUB_GROUP_NAME
        else:
            product['Group Name'] = group_name
            product['Sub Parent Product Number'] = ''

        product['Product Description'] = str(data.get('description', product.get('Product Description', '')) or '').strip()
        product['Product Brand'] = str(data.get('brand', product.get('Product Brand', '')) or '').strip()
        product['Product Package Size'] = str(data.get('package_size', product.get('Product Package Size', '')) or '').strip()

        case_count_type = data.get('case_count_type', product.get('Case Count Type', 'No'))
        product['Case Count Type'] = str(case_count_type or 'No').strip() or 'No'

        if _is_assigned_sub_product(product):
            _move_product_to_end(product_num)

        if save_products_to_csv():
            return jsonify({'success': True, 'message': 'Product updated successfully', 'product': product})
        return jsonify({'success': False, 'message': 'Error saving product'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/products/update-case-count', methods=['POST'])
def update_case_count_type():
    """Update Case Count Type for a product."""
    try:
        data = request.json or {}
        product_num = _normalize_product_number(data.get('product_number', ''))
        case_count_type = str(data.get('case_count_type', 'No') or 'No').strip() or 'No'

        if not product_num:
            return jsonify({'success': False, 'message': 'Product number is required'})

        product = _find_product(product_num)
        if product is None:
            return jsonify({'success': False, 'message': 'Product not found'})

        product['Case Count Type'] = case_count_type
        if save_products_to_csv():
            return jsonify({'success': True, 'message': f'Case Count Type updated to {case_count_type}'})
        return jsonify({'success': False, 'message': 'Error saving product'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/products/delete', methods=['POST'])
def delete_product():
    """Delete a product and clear any sub links pointing to it."""
    try:
        data = request.json or {}
        product_num = _normalize_product_number(data.get('product_number', ''))

        if not product_num:
            return jsonify({'success': False, 'message': 'Product number is required'})

        global products_list
        before_count = len(products_list)
        products_list = [
            product for product in products_list
            if _normalize_product_number(product.get('Product Number', '')) != product_num
        ]

        if len(products_list) == before_count:
            return jsonify({'success': False, 'message': 'Product not found'})

        for product in products_list:
            if _normalize_sub_parent_product_number(product.get('Sub Parent Product Number', '')) == product_num:
                product['Sub Parent Product Number'] = ''
                if _is_assigned_sub_product(product):
                    product['Group Name'] = 'Unassigned'

        if save_products_to_csv():
            return jsonify({'success': True, 'message': 'Product deleted successfully'})
        return jsonify({'success': False, 'message': 'Error saving product'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


# Order Management Endpoints
@app.route('/api/orders/upload', methods=['POST'])
def upload_orders():
    """Upload order CSV for a location"""
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'message': 'No file uploaded'})
        
        file = request.files['file']
        location = request.form.get('location', 'Kingsville')
        order_date = request.form.get('order_date')
        
        if file.filename == '':
            return jsonify({'success': False, 'message': 'No file selected'})
        
        if not file.filename.endswith('.csv'):
            return jsonify({'success': False, 'message': 'File must be a CSV'})
        
        if not order_date:
            return jsonify({'success': False, 'message': 'Please provide an order date'})
        
        # Read and parse CSV
        df = pd.read_csv(file)
        
        # Check for required columns (flexible column name matching)
        possible_product_cols = ['Product Number', 'Product #', 'ProductNumber', 'product_number', 'SKU', 'Item Number', 'Item #']
        possible_quantity_cols = ['Quantity', 'Qty', 'Count', 'quantity', 'qty', 'count', 'Amount', 'Order Quantity', 'Order Qty']
        possible_unit_price_cols = ['Unit Price', 'UnitPrice', 'Price', 'Unit Cost', 'Cost', 'G']
        possible_extended_price_cols = ['Extended Price', 'ExtendedPrice', 'Ext Price', 'Total Price', 'H']
        
        product_col = None
        quantity_col = None
        unit_price_col = None
        extended_price_col = None
        
        for col in df.columns:
            col_lower = str(col).strip().lower()
            if not product_col:
                for possible in possible_product_cols:
                    if col.strip() == possible or col_lower == possible.lower():
                        product_col = col
                        break
            if not quantity_col:
                for possible in possible_quantity_cols:
                    if col.strip() == possible or col_lower == possible.lower():
                        quantity_col = col
                        break
            if not unit_price_col:
                for possible in possible_unit_price_cols:
                    if col.strip() == possible or col_lower == possible.lower():
                        unit_price_col = col
                        break
            if not extended_price_col:
                for possible in possible_extended_price_cols:
                    if col.strip() == possible or col_lower == possible.lower():
                        extended_price_col = col
                        break

        if unit_price_col is None and len(df.columns) >= 7:
            unit_price_col = df.columns[6]
        if extended_price_col is None and len(df.columns) >= 8:
            extended_price_col = df.columns[7]
        
        if not product_col or not quantity_col:
            return jsonify({
                'success': False, 
                'message': f'CSV must contain Product Number and Quantity columns. Found columns: {", ".join(df.columns)}'
            })
        
        # Parse order data
        orders = {}
        product_prices = {}
        product_extended_prices = {}
        for _, row in df.iterrows():
            product_num = str(row.get(product_col, '')).strip()
            try:
                qty_value = row.get(quantity_col, 0)
                # Treat empty/blank/dash as 0
                if qty_value == '' or pd.isna(qty_value) or str(qty_value).strip() in ['-', '_', 'N/A', 'n/a', 'NA']:
                    quantity = 0
                else:
                    quantity = float(str(qty_value).strip())
            except (ValueError, TypeError):
                quantity = 0

            unit_price = None
            if unit_price_col is not None:
                try:
                    price_raw = str(row.get(unit_price_col, '')).strip()
                    if price_raw and price_raw.upper() != 'NAN':
                        unit_price = float(price_raw.replace('$', '').replace(',', ''))
                except (ValueError, TypeError):
                    unit_price = None

            extended_price = None
            if extended_price_col is not None:
                try:
                    ext_raw = str(row.get(extended_price_col, '')).strip()
                    if ext_raw and ext_raw.upper() != 'NAN':
                        extended_price = float(ext_raw.replace('$', '').replace(',', ''))
                except (ValueError, TypeError):
                    extended_price = None
            if product_num and quantity >= 0:
                orders[product_num] = quantity
                if unit_price is not None and unit_price >= 0:
                    product_prices[product_num] = round(unit_price, 4)
                if extended_price is not None and extended_price >= 0:
                    product_extended_prices[product_num] = round(extended_price, 4)
        
        # Store order data
        if location not in order_data:
            order_data[location] = {}
        order_data[location][order_date] = orders
        
        # Save to database
        save_orders_database()

        if product_prices:
            add_order_price_entry(
                location=location,
                order_date=order_date,
                filename=file.filename,
                product_prices=product_prices,
                product_extended_prices=product_extended_prices
            )
        
        return jsonify({'success': True, 'message': 'Orders uploaded successfully', 
                       'order_count': len(orders),
                       'prices_captured': len(product_prices)})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/orders/upload-invoice', methods=['POST'])
def upload_invoice():
    """Upload invoice CSV from food provider"""
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'message': 'No file uploaded'})
        
        file = request.files['file']
        location = request.form.get('location', 'Kingsville')
        delivery_date = request.form.get('delivery_date')
        
        if file.filename == '':
            return jsonify({'success': False, 'message': 'No file selected'})
        
        if not file.filename.endswith('.csv'):
            return jsonify({'success': False, 'message': 'File must be a CSV'})
        
        if not delivery_date:
            return jsonify({'success': False, 'message': 'Please provide a delivery date'})
        
        # Read and parse CSV
        df = pd.read_csv(file)
        
        # Look for required columns from food provider invoice
        required_mapping = {
            'ProductNumber': ['ProductNumber', 'Product Number', 'Product#', 'SKU'],
            'QtyShip': ['QtyShip', 'Qty Ship', 'Quantity Shipped', 'Shipped', 'Qty'],
            'UnitPrice': ['UnitPrice', 'Unit Price', 'Price', 'Unit Cost', 'Cost', 'Net Price'],
            'PricingUnit': ['PricingUnit', 'Pricing Unit', 'Unit', 'UOM'],
            'PackingSize': ['PackingSize', 'Packing Size', 'Pack Size', 'Package Size'],
            'ProductDescription': ['ProductDescription', 'Product Description', 'Description', 'Item Description'],
            'ProductLabel': ['Product Label', 'ProductLabel', 'Brand', 'Label', 'Manufacturer']
        }
        
        column_map = {}
        for field, possible_names in required_mapping.items():
            found = False
            for col in df.columns:
                if col.strip() in possible_names:
                    column_map[field] = col.strip()
                    found = True
                    break
            if not found and field not in ['UnitPrice', 'PricingUnit', 'PackingSize', 'ProductDescription', 'ProductLabel']:  # Optional columns
                return jsonify({
                    'success': False,
                    'message': f'Could not find {field} column. Available columns: {", ".join(df.columns.tolist())}'
                })
        
        # Parse order data from invoice
        orders = {}
        product_prices = {}
        matched_count = 0
        unmatched_products = []
        new_products_created = []
        line_items = []
        import_id = f"INV-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
        
        for _, row in df.iterrows():
            product_num = _normalize_product_number(row[column_map['ProductNumber']])
            raw_description = str(row.get(column_map['ProductDescription'], '')).strip() if 'ProductDescription' in column_map else ''
            raw_brand = str(row.get(column_map['ProductLabel'], '')).strip() if 'ProductLabel' in column_map else ''
            raw_package_size = str(row.get(column_map['PackingSize'], '')).strip() if 'PackingSize' in column_map else ''
            existing_product = _find_product(product_num)

            try:
                qty = float(row[column_map['QtyShip']])
            except (ValueError, TypeError):
                qty = 0

            unit_price = None
            if 'UnitPrice' in column_map:
                raw_price = str(row.get(column_map['UnitPrice'], '')).strip()
                if raw_price:
                    try:
                        normalized_price = raw_price.replace('$', '').replace(',', '')
                        unit_price = float(normalized_price)
                    except (ValueError, TypeError):
                        unit_price = None
            
            # Check PricingUnit and adjust quantity for cases
            if 'PricingUnit' in column_map and 'PackingSize' in column_map:
                pricing_unit = str(row[column_map['PricingUnit']]).strip().upper()
                packing_size = raw_package_size
                
                # If sold as case (CS), multiply by case pack size
                # EXCEPT for products marked as Case Count Type - keep those as case count
                if pricing_unit == 'CS':
                    # Find the product and check if it's marked as Case Count Type
                    product_info = existing_product
                    is_case_count = product_info and str(product_info.get('Case Count Type', 'No')).upper() == 'YES'
                    
                    # Debug logging
                    if product_info:
                        case_count_value = product_info.get('Case Count Type', 'Not Set')
                        print(f"Product {product_num}: Case Count Type = '{case_count_value}', is_case_count = {is_case_count}")
                    else:
                        print(f"Product {product_num}: Product not found in products_list!")
                    
                    # Also check legacy hardcoded list for backwards compatibility
                    if product_num in CASE_COUNT_PRODUCTS:
                        is_case_count = True
                        print(f"Product {product_num}: Found in legacy CASE_COUNT_PRODUCTS list")
                    
                    if not is_case_count:
                        # Convert case qty to unit qty using package-size multiplier rules.
                        try:
                            case_pack = _parse_case_pack_multiplier(packing_size)
                            original_qty = qty
                            qty = qty * case_pack
                            print(f"✓ Product {product_num}: MULTIPLIED - {original_qty} cases × {case_pack} = {qty} units")
                        except (ValueError, IndexError):
                            pass  # If parsing fails, use original quantity
                    else:
                        # Keep as case count for special products
                        print(f"✓ Product {product_num}: CASE COUNT - keeping qty as {qty} cases (NOT multiplied)")
            
            if product_num and qty >= 0:
                storage_product_num = product_num
                matched_via = 'exact'
                if existing_product:
                    orders[storage_product_num] = round(_safe_float(orders.get(storage_product_num, 0), 0.0) + qty, 4)
                    if unit_price is not None and unit_price >= 0:
                        product_prices[storage_product_num] = round(unit_price, 4)
                    matched_count += 1
                else:
                    matched_via = 'new_product'
                    # Create new product from invoice data
                    new_product = {
                        'Product Number': product_num,
                        'Product Description': raw_description or 'Unknown Product',
                        'Product Brand': raw_brand or 'Unknown Brand',
                        'Product Package Size': raw_package_size,
                        'Group Name': 'Unassigned',  # Default group for new products
                        'Case Count Type': 'No',  # Default to regular product
                        'Sub Parent Product Number': ''
                    }
                    
                    # Add to products list
                    products_list.append(new_product)
                    new_products_created.append(product_num)
                    
                    # Still record the order
                    orders[storage_product_num] = round(_safe_float(orders.get(storage_product_num, 0), 0.0) + qty, 4)
                    if unit_price is not None and unit_price >= 0:
                        product_prices[storage_product_num] = round(unit_price, 4)
                    matched_count += 1

                if matched_via == 'new_product':
                    unmatched_products.append(product_num)

                line_items.append({
                    'raw_product_number': product_num,
                    'raw_description': raw_description,
                    'raw_brand': raw_brand,
                    'raw_package_size': raw_package_size,
                    'canonical_product_number': storage_product_num,
                    'matched_via': matched_via,
                    'quantity': round(qty, 4),
                    'unit_price': round(unit_price, 4) if unit_price is not None and unit_price >= 0 else None
                })
        
        # Save new products to CSV if any were created
        if new_products_created:
            print(f"✓ Creating {len(new_products_created)} new products from invoice")
            print(f"  Product numbers: {', '.join(new_products_created)}")
            if save_products_to_csv():
                print(f"✓ Successfully saved {len(new_products_created)} new products to CSV")
            else:
                print("✗ ERROR: Failed to save new products to CSV!")
        
        # Merge order data (add to existing orders for the same date instead of replacing)
        if location not in order_data:
            order_data[location] = {}
        if delivery_date not in order_data[location]:
            order_data[location][delivery_date] = {}
        
        # Merge quantities - if product already exists for this date, add the quantities
        for product_num, qty in orders.items():
            if product_num in order_data[location][delivery_date]:
                order_data[location][delivery_date][product_num] += qty
            else:
                order_data[location][delivery_date][product_num] = qty
        
        # Save to database
        save_orders_database()
        
        # Add to import log
        import_id = add_invoice_import_entry(
            location=location,
            delivery_date=delivery_date,
            filename=file.filename,
            products_imported=orders,
            new_products=new_products_created,
            matched_count=matched_count,
            product_prices=product_prices,
            line_items=line_items,
            import_id=import_id
        )
        
        message = f'Invoice imported successfully! Import ID: {import_id}<br>Matched {matched_count} products.'
        if new_products_created:
            message += f' Created {len(new_products_created)} new products.'
        
        return jsonify({
            'success': True,
            'message': message,
            'import_id': import_id,
            'matched_count': matched_count,
            'unmatched_count': len(unmatched_products),
            'unmatched_products': unmatched_products[:10] if unmatched_products else [],
            'new_products_created': len(new_products_created),
            'new_product_numbers': new_products_created[:10] if new_products_created else [],
            'prices_captured': len(product_prices),
            'total_items': len(orders)
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/invoices/import-log', methods=['GET'])
def get_invoice_import_log():
    """Get the invoice import log"""
    try:
        # Return log in reverse chronological order (newest first)
        return jsonify({
            'success': True,
            'imports': sorted(invoice_import_log, key=lambda x: x['timestamp'], reverse=True)
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/invoices/import/<import_id>', methods=['GET'])
def get_invoice_import_details(import_id):
    """Get details of a specific invoice import"""
    try:
        import_entry = next((entry for entry in invoice_import_log if entry['import_id'] == import_id), None)
        
        if not import_entry:
            return jsonify({'success': False, 'message': 'Import not found'})
        
        return jsonify({
            'success': True,
            'import': import_entry
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/invoices/import/<import_id>', methods=['DELETE'])
def delete_invoice_import(import_id):
    """Delete/reverse a specific invoice import"""
    try:
        import_entry = next((entry for entry in invoice_import_log if entry['import_id'] == import_id), None)
        
        if not import_entry:
            return jsonify({'success': False, 'message': 'Import not found'})
        
        # Remove the quantities from order_data
        location = import_entry['location']
        delivery_date = import_entry['delivery_date']
        products = import_entry['products']
        
        if location in order_data and delivery_date in order_data[location]:
            for product_num, qty in products.items():
                if product_num in order_data[location][delivery_date]:
                    order_data[location][delivery_date][product_num] -= qty
                    # Remove if quantity becomes 0 or negative
                    if order_data[location][delivery_date][product_num] <= 0:
                        del order_data[location][delivery_date][product_num]
            
            # Clean up empty dates
            if not order_data[location][delivery_date]:
                del order_data[location][delivery_date]
        
        # Remove from log
        invoice_import_log.remove(import_entry)
        
        # Save changes
        save_orders_database()
        save_invoice_import_log()
        
        return jsonify({
            'success': True,
            'message': f'Import {import_id} has been reversed and removed'
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})


@app.route('/api/orders/calculate', methods=['POST'])
def calculate_official_order():
    """Calculate official order: Order - Inventory"""
    try:
        data = request.json
        location = data.get('location')
        order_date = data.get('order_date')
        inventory_date = data.get('inventory_date')
        
        # Get order data
        if location not in order_data or order_date not in order_data[location]:
            return jsonify({'success': False, 'message': 'No order found for this date'})
        
        orders = order_data[location][order_date]
        
        # Get inventory data
        inventory = {}
        if location in inventory_data and inventory_date in inventory_data[location]:
            inventory = inventory_data[location][inventory_date]
        
        # Calculate: Official Order = Order - Inventory
        official_order = {}
        for product_num, order_qty in orders.items():
            inventory_qty = inventory.get(product_num, 0)
            official_qty = max(0, order_qty - inventory_qty)  # Can't be negative
            if official_qty > 0:
                official_order[product_num] = official_qty
        
        return jsonify({
            'success': True,
            'official_order': official_order,
            'order_total': sum(orders.values()),
            'inventory_total': sum(inventory.values()),
            'official_total': sum(official_order.values())
        })
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
@app.route('/api/reports/estimated-vs-actual', methods=['POST'])
def get_estimated_vs_actual_report():
    """Build expected on-hand inventory using last count, receipts, and depletion."""
    try:
        data = request.get_json(silent=True) or {}
        location = (data.get('location') or 'Kingsville').strip()
        report_date_str = (data.get('date') or '').strip()
        lookback_days = int(data.get('lookback_days', 56))
        include_zero_rows = _parse_bool_value(data.get('include_zero_rows'), default=False)

        if not report_date_str:
            return jsonify({'success': False, 'message': 'Date is required (YYYY-MM-DD).'}), 400

        lookback_days = max(14, min(365, lookback_days))
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date()
        response = _build_expected_on_hand_report(location, report_date, lookback_days, include_zero_rows=include_zero_rows)
        return jsonify(response)
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid date format. Use YYYY-MM-DD.'}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/reports/estimated-vs-actual/export', methods=['GET'])
def export_estimated_vs_actual_report_csv():
    """Export expected on-hand inventory report as CSV."""
    try:
        location = (request.args.get('location') or 'Kingsville').strip()
        report_date_str = (request.args.get('date') or '').strip()
        lookback_days = int(request.args.get('lookback_days', 56))
        include_zero_rows = _parse_bool_value(request.args.get('include_zero_rows'), default=False)

        if not report_date_str:
            return jsonify({'success': False, 'message': 'Date is required (YYYY-MM-DD).'}), 400

        lookback_days = max(14, min(365, lookback_days))
        report_date = datetime.strptime(report_date_str, '%Y-%m-%d').date()
        report = _build_expected_on_hand_report(location, report_date, lookback_days, include_zero_rows=include_zero_rows)
        rows = report.get('rows', [])
        summary = report.get('summary', {}) or {}

        export_rows = []
        for item in rows:
            export_rows.append({
                'Product Number': item.get('product_number', ''),
                'Description': item.get('description', ''),
                'Brand': item.get('brand', ''),
                'Group': item.get('group', ''),
                'Package Size': item.get('package_size', ''),
                'Starting Inventory': item.get('starting_inventory', 0),
                'Receipts Since Count': item.get('receipts_since_count', 0),
                'Avg Daily Depletion': item.get('avg_daily_depletion', 0),
                'Estimated Depletion': item.get('estimated_depletion', 0),
                'Expected On Hand': item.get('expected_on_hand', 0),
                'Actual Qty': item.get('actual_qty', ''),
                'Variance': item.get('variance', ''),
                'Variance %': item.get('variance_pct', ''),
                'Status': item.get('status', ''),
                'Usage Source': item.get('usage_source', ''),
                'Periods Counted': item.get('periods_counted', 0)
            })

        output = io.StringIO()
        output.write('Expected On Hand Inventory Report\n')
        output.write(f'Location,{location}\n')
        output.write(f'Date,{report_date_str}\n')
        output.write(f'Lookback Days,{lookback_days}\n')
        output.write(f'Calculation Method,{report.get("calculation_method", "")}\n')
        output.write(f'Starting Snapshot Date,{report.get("starting_snapshot_date", "")}\n')
        output.write(f'Days Since Count,{report.get("days_since_count", 0)}\n')
        output.write(f'Actual Snapshot Available,{"Yes" if report.get("actual_snapshot_available") else "No"}\n')
        output.write('\n')
        output.write('Summary Metric,Value\n')
        output.write(f'Expected Total,{summary.get("expected_total", 0)}\n')
        output.write(f'Actual Total,{"" if summary.get("actual_total") is None else summary.get("actual_total")}\n')
        output.write(f'Variance Total,{"" if summary.get("variance_total") is None else summary.get("variance_total")}\n')
        output.write(f'Accuracy %,{"" if summary.get("accuracy_pct") is None else summary.get("accuracy_pct")}\n')
        output.write(f'Products Compared,{summary.get("products_compared", 0)}\n')
        output.write(f'Count Windows Used,{summary.get("count_windows_used", 0)}\n')
        output.write(f'Order Days in Lookback,{summary.get("order_days_in_window", 0)}\n')
        output.write(f'Receipt Days Since Count,{summary.get("receipt_days_since_count", 0)}\n')
        output.write('\n')

        if export_rows:
            pd.DataFrame(export_rows).to_csv(output, index=False)
        else:
            output.write('Product Number,Description,Brand,Group,Package Size,Starting Inventory,Receipts Since Count,Avg Daily Depletion,Estimated Depletion,Expected On Hand,Actual Qty,Variance,Variance %,Status,Usage Source,Periods Counted\n')

        output.seek(0)
        filename = f"expected_on_hand_{location}_{report_date_str}.csv"
        return send_file(
            io.BytesIO(output.getvalue().encode('utf-8')),
            mimetype='text/csv',
            as_attachment=True,
            download_name=filename
        )
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid date format. Use YYYY-MM-DD.'}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/orders/list', methods=['GET'])
def list_orders():
    """List all orders"""
    result = []
    for location in order_data:
        for order_date in order_data[location]:
            result.append({
                'location': location,
                'date': order_date,
                'item_count': len(order_data[location][order_date])
            })
    return jsonify(result)


@app.route('/api/forecast/orders', methods=['POST'])
def forecast_orders():
    """Forecast upcoming order quantities by product using recent order and inventory history."""
    try:
        data = request.get_json(silent=True) or {}
        location = data.get('location')
        target_date_str = data.get('target_date')
        lookback_days = int(data.get('lookback_days', 56))

        if not location:
            return jsonify({'success': False, 'message': 'Location is required'}), 400
        if not target_date_str:
            return jsonify({'success': False, 'message': 'Target date is required'}), 400
        if lookback_days < 14:
            lookback_days = 14
        if lookback_days > 365:
            lookback_days = 365

        target_date = datetime.strptime(target_date_str, '%Y-%m-%d').date()
        start_date = target_date - timedelta(days=lookback_days)
        weekday_profile_map = {
            6: {'label': 'Sunday', 'weight': 1.12, 'priority': 'medium'},
            1: {'label': 'Tuesday', 'weight': 1.30, 'priority': 'heavy'},
            2: {'label': 'Wednesday', 'weight': 1.30, 'priority': 'heavy'},
            3: {'label': 'Thursday', 'weight': 1.45, 'priority': 'busiest'}
        }
        weekday_profile = weekday_profile_map.get(
            target_date.weekday(),
            {'label': target_date.strftime('%A'), 'weight': 1.0, 'priority': 'normal'}
        )

        location_orders = order_data.get(location, {})
        location_inventory = inventory_data.get(location, {})

        # Latest inventory snapshot at or before target date
        latest_inventory_date = None
        latest_inventory = {}
        inv_candidates = []
        for inv_date_str in location_inventory.keys():
            try:
                inv_date = datetime.strptime(inv_date_str, '%Y-%m-%d').date()
                if inv_date <= target_date:
                    inv_candidates.append((inv_date, inv_date_str))
            except Exception:
                continue

        if inv_candidates:
            inv_candidates.sort(key=lambda x: x[0])
            latest_inventory_date = inv_candidates[-1][1]
            latest_inventory = location_inventory.get(latest_inventory_date, {})

        # Build order history in lookback window
        product_order_history = {}
        window_order_dates = set()
        for order_date_str, product_map in location_orders.items():
            try:
                order_date = datetime.strptime(order_date_str, '%Y-%m-%d').date()
            except Exception:
                continue

            if order_date < start_date or order_date > target_date:
                continue

            window_order_dates.add(order_date_str)

            for product_num, qty in product_map.items():
                try:
                    qty_val = float(qty)
                except (ValueError, TypeError):
                    qty_val = 0.0

                product_order_history.setdefault(str(product_num), []).append({
                    'date': order_date,
                    'qty': max(0.0, qty_val)
                })

        target_weekday = target_date.weekday()
        results = []

        # Preserve CSV product order in results
        for product in products_list:
            product_num = str(product.get('Product Number', ''))
            if not product_num:
                continue

            events = product_order_history.get(product_num, [])
            events.sort(key=lambda x: x['date'])
            quantities = [e['qty'] for e in events if e['qty'] > 0]
            event_count = len(quantities)

            if event_count > 0:
                recent = quantities[-8:]
                weights = list(range(1, len(recent) + 1))
                weighted_sum = sum(q * w for q, w in zip(recent, weights))
                baseline = weighted_sum / sum(weights)

                weekday_quantities = [
                    e['qty'] for e in events
                    if e['qty'] > 0 and e['date'].weekday() == target_weekday
                ]
                weekday_count = len(weekday_quantities)

                if weekday_count >= 2:
                    overall_avg = sum(quantities) / len(quantities)
                    weekday_avg = sum(weekday_quantities) / len(weekday_quantities)
                    if overall_avg > 0:
                        dow_factor = weekday_avg / overall_avg
                    else:
                        dow_factor = 1.0
                    dow_factor = max(0.7, min(1.4, dow_factor))
                else:
                    dow_factor = 1.0

                profile_factor = float(weekday_profile.get('weight', 1.0) or 1.0)
                predicted_demand = round(max(0.0, baseline * dow_factor * profile_factor), 2)
            else:
                weekday_count = 0
                predicted_demand = 0.0

            current_inventory = float(latest_inventory.get(product_num, 0) or 0)
            recommended_order = round(max(0.0, predicted_demand - current_inventory), 2)
            recommended_order_rounded = int(math.ceil(recommended_order)) if recommended_order > 0 else 0

            if predicted_demand <= 0:
                risk_level = 'low'
            elif current_inventory <= (predicted_demand * 0.3):
                risk_level = 'high'
            elif current_inventory >= (predicted_demand * 2.0):
                risk_level = 'overstock'
            else:
                risk_level = 'normal'

            confidence_score = min(1.0, (event_count / 10.0)) * 0.7 + min(1.0, (weekday_count / 4.0)) * 0.3
            if confidence_score >= 0.75:
                confidence = 'high'
            elif confidence_score >= 0.45:
                confidence = 'medium'
            else:
                confidence = 'low'

            results.append({
                'product_number': product_num,
                'description': product.get('Product Description', ''),
                'brand': product.get('Product Brand', ''),
                'package_size': product.get('Product Package Size', ''),
                'group': product.get('Group Name', ''),
                'predicted_demand': predicted_demand,
                'current_inventory': round(current_inventory, 2),
                'recommended_order': recommended_order,
                'recommended_order_rounded': recommended_order_rounded,
                'risk_level': risk_level,
                'confidence': confidence,
                'history_events': event_count,
                'weekday_events': weekday_count
            })

        total_recommended = round(sum(item['recommended_order'] for item in results), 2)
        total_recommended_rounded = int(sum(item.get('recommended_order_rounded', 0) for item in results))
        high_risk_count = sum(1 for item in results if item['risk_level'] == 'high')
        products_with_history = sum(1 for item in results if item['history_events'] > 0)
        products_with_weekday_history = sum(1 for item in results if item['weekday_events'] > 0)
        total_products = len(results)
        history_coverage_ratio = (products_with_history / total_products) if total_products else 0.0
        inventory_coverage_count = len(latest_inventory)

        health_score = 0
        if len(window_order_dates) >= 6:
            health_score += 2
        elif len(window_order_dates) >= 3:
            health_score += 1

        if latest_inventory_date:
            health_score += 2

        if history_coverage_ratio >= 0.35:
            health_score += 2
        elif history_coverage_ratio >= 0.15:
            health_score += 1

        if products_with_history > 0 and (products_with_weekday_history / products_with_history) >= 0.25:
            health_score += 1

        if health_score >= 6:
            health_rating = 'excellent'
        elif health_score >= 4:
            health_rating = 'good'
        elif health_score >= 2:
            health_rating = 'fair'
        else:
            health_rating = 'low'

        data_health = {
            'rating': health_rating,
            'order_days_in_window': len(window_order_dates),
            'products_with_history': products_with_history,
            'products_with_weekday_history': products_with_weekday_history,
            'history_coverage_pct': round(history_coverage_ratio * 100, 1),
            'latest_inventory_available': bool(latest_inventory_date),
            'latest_inventory_date': latest_inventory_date,
            'inventory_products_in_snapshot': inventory_coverage_count,
            'missing_inventory_products': max(0, total_products - inventory_coverage_count)
        }

        return jsonify({
            'success': True,
            'location': location,
            'target_date': target_date_str,
            'weekday_profile': weekday_profile,
            'lookback_days': lookback_days,
            'history_start_date': start_date.isoformat(),
            'latest_inventory_date': latest_inventory_date,
            'total_products': len(results),
            'total_recommended_order': total_recommended,
            'total_recommended_order_rounded': total_recommended_rounded,
            'high_risk_products': high_risk_count,
            'data_health': data_health,
            'results': results
        })
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid target date format. Use YYYY-MM-DD'}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/transfers/analyze', methods=['POST'])
def analyze_transfers():
    """Suggest inventory transfers between two locations using latest inventory and recent order demand."""
    try:
        data = request.get_json(silent=True) or {}
        location_a = (data.get('location_a') or 'Kingsville').strip()
        location_b = (data.get('location_b') or 'Alice').strip()
        as_of_date_str = (data.get('as_of_date') or datetime.now().strftime('%Y-%m-%d')).strip()
        lookback_days = int(data.get('lookback_days', 56))

        if not location_a or not location_b:
            return jsonify({'success': False, 'message': 'Both locations are required.'}), 400
        if location_a == location_b:
            return jsonify({'success': False, 'message': 'Choose two different locations.'}), 400

        lookback_days = max(14, min(365, lookback_days))

        target_date = datetime.strptime(as_of_date_str, '%Y-%m-%d').date()
        start_date = target_date - timedelta(days=lookback_days)
        target_weekday = target_date.weekday()

        def get_latest_inventory_snapshot(location_name):
            location_inventory = inventory_data.get(location_name, {})
            latest_date = None
            latest_map = {}
            inv_candidates = []

            for inv_date_str in location_inventory.keys():
                try:
                    inv_date = datetime.strptime(inv_date_str, '%Y-%m-%d').date()
                    if inv_date <= target_date:
                        inv_candidates.append((inv_date, inv_date_str))
                except Exception:
                    continue

            if inv_candidates:
                inv_candidates.sort(key=lambda x: x[0])
                latest_date = inv_candidates[-1][1]
                latest_map = location_inventory.get(latest_date, {})

            return latest_date, latest_map

        def build_predicted_demand_map(location_name):
            location_orders = order_data.get(location_name, {})
            product_order_history = {}

            for order_date_str, product_map in location_orders.items():
                try:
                    order_date = datetime.strptime(order_date_str, '%Y-%m-%d').date()
                except Exception:
                    continue

                if order_date < start_date or order_date > target_date:
                    continue

                for product_num, qty in product_map.items():
                    try:
                        qty_val = float(qty)
                    except (ValueError, TypeError):
                        qty_val = 0.0

                    product_order_history.setdefault(str(product_num), []).append({
                        'date': order_date,
                        'qty': max(0.0, qty_val)
                    })

            predicted = {}

            for product in products_list:
                product_num = str(product.get('Product Number', ''))
                if not product_num:
                    continue

                events = product_order_history.get(product_num, [])
                events.sort(key=lambda x: x['date'])
                quantities = [e['qty'] for e in events if e['qty'] > 0]

                if quantities:
                    recent = quantities[-8:]
                    weights = list(range(1, len(recent) + 1))
                    weighted_sum = sum(q * w for q, w in zip(recent, weights))
                    baseline = weighted_sum / sum(weights)

                    weekday_quantities = [
                        e['qty'] for e in events
                        if e['qty'] > 0 and e['date'].weekday() == target_weekday
                    ]

                    if len(weekday_quantities) >= 2:
                        overall_avg = sum(quantities) / len(quantities)
                        weekday_avg = sum(weekday_quantities) / len(weekday_quantities)
                        dow_factor = (weekday_avg / overall_avg) if overall_avg > 0 else 1.0
                        dow_factor = max(0.7, min(1.4, dow_factor))
                    else:
                        dow_factor = 1.0

                    predicted_val = round(max(0.0, baseline * dow_factor), 2)
                else:
                    predicted_val = 0.0

                predicted[product_num] = predicted_val

            return predicted

        latest_inv_date_a, latest_inv_a = get_latest_inventory_snapshot(location_a)
        latest_inv_date_b, latest_inv_b = get_latest_inventory_snapshot(location_b)

        predicted_a = build_predicted_demand_map(location_a)
        predicted_b = build_predicted_demand_map(location_b)

        recommendations = []

        for product in products_list:
            product_num = str(product.get('Product Number', ''))
            if not product_num:
                continue

            inv_a = float(latest_inv_a.get(product_num, 0) or 0)
            inv_b = float(latest_inv_b.get(product_num, 0) or 0)
            need_a = max(0.0, float(predicted_a.get(product_num, 0) or 0) - inv_a)
            need_b = max(0.0, float(predicted_b.get(product_num, 0) or 0) - inv_b)
            surplus_a = max(0.0, inv_a - float(predicted_a.get(product_num, 0) or 0))
            surplus_b = max(0.0, inv_b - float(predicted_b.get(product_num, 0) or 0))

            transfer_a_to_b = round(min(surplus_a, need_b), 2)
            transfer_b_to_a = round(min(surplus_b, need_a), 2)

            if transfer_a_to_b > 0:
                recommendations.append({
                    'from_location': location_a,
                    'to_location': location_b,
                    'product_number': product_num,
                    'description': product.get('Product Description', ''),
                    'group': product.get('Group Name', ''),
                    'transfer_qty': transfer_a_to_b,
                    'from_inventory': round(inv_a, 2),
                    'to_inventory': round(inv_b, 2),
                    'from_predicted_demand': round(float(predicted_a.get(product_num, 0) or 0), 2),
                    'to_predicted_demand': round(float(predicted_b.get(product_num, 0) or 0), 2),
                    'reason': f'{location_a} surplus and {location_b} shortage'
                })

            if transfer_b_to_a > 0:
                recommendations.append({
                    'from_location': location_b,
                    'to_location': location_a,
                    'product_number': product_num,
                    'description': product.get('Product Description', ''),
                    'group': product.get('Group Name', ''),
                    'transfer_qty': transfer_b_to_a,
                    'from_inventory': round(inv_b, 2),
                    'to_inventory': round(inv_a, 2),
                    'from_predicted_demand': round(float(predicted_b.get(product_num, 0) or 0), 2),
                    'to_predicted_demand': round(float(predicted_a.get(product_num, 0) or 0), 2),
                    'reason': f'{location_b} surplus and {location_a} shortage'
                })

        recommendations.sort(key=lambda x: x['transfer_qty'], reverse=True)

        return jsonify({
            'success': True,
            'as_of_date': as_of_date_str,
            'lookback_days': lookback_days,
            'location_a': location_a,
            'location_b': location_b,
            'latest_inventory_date_a': latest_inv_date_a,
            'latest_inventory_date_b': latest_inv_date_b,
            'total_recommendations': len(recommendations),
            'total_transfer_qty': round(sum(item['transfer_qty'] for item in recommendations), 2),
            'recommendations': recommendations
        })
    except ValueError:
        return jsonify({'success': False, 'message': 'Invalid date format. Use YYYY-MM-DD.'}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error generating transfer analysis: {str(e)}'}), 500


# ---------------------------------------------------------------------------
# ML Trend Analysis endpoint
# ---------------------------------------------------------------------------
# POST /api/ml/trends
# Body: { "location": "Kingsville", "lookback_days": 90 }
#
# Reads the orders and inventory databases, runs linear regression per product,
# and returns:
#   - trend direction (increasing / decreasing / stable) per product
#   - slope_per_week: how many units/cases the demand is changing each week
#   - r2: how well the straight-line model fits (0=noise, 1=perfect fit)
#   - predicted_next_order: ML projection for the next order quantity
#   - volatility: how erratic the ordering pattern is
#   - dow_averages: average demand broken down by day of the week
#   - busiest_day: which weekday typically drives the highest orders
#   - price_trends: cost drift per product (rising/falling/stable)
#   - summary: aggregate counts across all products
# ---------------------------------------------------------------------------
@app.route('/api/ml/trends', methods=['POST'])
def ml_trends():
    """Run ML trend analysis for a location and return per-product insights."""
    try:
        data = request.get_json(silent=True) or {}
        location = (data.get('location') or '').strip()
        # How far back to look — default 90 days, minimum 14, maximum 365
        lookback_days = int(data.get('lookback_days', 90))

        if not location:
            return jsonify({'success': False, 'message': 'Location is required'}), 400

        # Clamp to sensible range
        lookback_days = max(14, min(365, lookback_days))

        # Call the ML module, passing all global data stores from app.py
        result = analyze_product_trends(
            order_data=order_data,           # all uploaded order CSVs
            inventory_data=inventory_data,   # all uploaded inventory snapshots
            products_list=products_list,     # product catalog (names, brands, groups)
            location=location,
            lookback_days=lookback_days,
            order_price_log=order_price_log  # price observations from order CSVs
        )

        result['success'] = True
        return jsonify(result)

    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


# POST /api/ml/order-impact
# Body: { "location": "Kingsville", "lookback_days": 90, "days_to_next_count": 6 }
#
# Pairs consecutive inventory snapshots with orders received between them to compute:
#   - avg_daily_rate: how fast each product is consumed (work week Sun-Sat)
#   - projected_on_hand_after_order: current stock + predicted next order (OLS)
#   - projected_remaining_at_count: estimated stock at next Sunday count
#   - burn_down_days: how many days until the item runs out at current usage rate
# ---------------------------------------------------------------------------
@app.route('/api/ml/order-impact', methods=['POST'])
def ml_order_impact():
    """Analyze order impact: per-product consumption rates and post-order stock projections."""
    try:
        data = request.get_json(silent=True) or {}
        location           = (data.get('location') or '').strip()
        lookback_days      = int(data.get('lookback_days', 90))
        days_to_next_count = int(data.get('days_to_next_count', 7))

        if not location:
            return jsonify({'success': False, 'message': 'Location is required'}), 400

        lookback_days      = max(14, min(365, lookback_days))
        days_to_next_count = max(1,  min(30,  days_to_next_count))

        result = analyze_order_impact(
            order_data=order_data,
            inventory_data=inventory_data,
            products_list=products_list,
            location=location,
            lookback_days=lookback_days,
            days_to_next_count=days_to_next_count,
        )

        result['success'] = True
        return jsonify(result)

    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/inventory/upload', methods=['POST'])
def upload_inventory():
    """Upload inventory CSV for a location, supporting single-date or multi-date rows."""
    try:
        if 'file' not in request.files:
            return jsonify({'success': False, 'message': 'No file uploaded'})
        
        file = request.files['file']
        location = request.form.get('location', 'Kingsville')
        inventory_date = (request.form.get('inventory_date') or '').strip()
        
        if file.filename == '':
            return jsonify({'success': False, 'message': 'No file selected'})
        
        if not file.filename.endswith('.csv'):
            return jsonify({'success': False, 'message': 'File must be a CSV'})
        
        def normalize_date(value):
            if value is None:
                return None
            text = str(value).strip()
            if not text or text.lower() in ['nan', 'nat', 'none', 'null']:
                return None

            parsed = pd.to_datetime(text, errors='coerce')
            if pd.isna(parsed):
                return None

            return parsed.strftime('%Y-%m-%d')

        def parse_quantity(value):
            if value == '' or pd.isna(value) or str(value).strip() in ['-', '_', 'N/A', 'n/a', 'NA']:
                return 0.0
            try:
                return float(str(value).strip())
            except (ValueError, TypeError):
                return 0.0

        def detect_wide_inventory_layout(raw_df):
            if raw_df.shape[0] < 3 or raw_df.shape[1] < 3:
                return None

            product_labels = ['product #', 'product number', 'productnumber', 'sku']
            product_name_labels = ['product name', 'product description', 'description', 'name', 'product_name']

            max_header_row = min(4, raw_df.shape[0])
            for header_row_idx in range(max_header_row):
                row_values = [str(v).strip().lower() for v in raw_df.iloc[header_row_idx].tolist()]
                if len(row_values) < 2:
                    continue

                product_ok = row_values[0] in product_labels
                product_name_ok = row_values[1] in product_name_labels
                if not (product_ok and product_name_ok):
                    continue

                for date_row_idx in range(header_row_idx):
                    first_date_col_idx = None
                    for col_idx in range(2, raw_df.shape[1]):
                        if normalize_date(raw_df.iat[date_row_idx, col_idx]):
                            first_date_col_idx = col_idx
                            break

                    if first_date_col_idx is not None:
                        return {
                            'header_row_idx': header_row_idx,
                            'date_row_idx': date_row_idx,
                            'first_date_col_idx': first_date_col_idx
                        }

            return None

        def is_wide_inventory_format(raw_df):
            return detect_wide_inventory_layout(raw_df) is not None

        def parse_wide_inventory(raw_df, valid_product_numbers):
            inventories_by_date = {}
            matched_products = 0
            unmatched_products = []
            invalid_date_rows = 0

            layout = detect_wide_inventory_layout(raw_df)
            if not layout:
                return inventories_by_date, matched_products, unmatched_products, invalid_date_rows

            date_columns = []
            for col_idx in range(layout['first_date_col_idx'], raw_df.shape[1]):
                parsed_date = normalize_date(raw_df.iat[layout['date_row_idx'], col_idx])
                if parsed_date:
                    date_columns.append((col_idx, parsed_date))

            if not date_columns:
                return inventories_by_date, matched_products, unmatched_products, invalid_date_rows

            for row_idx in range(layout['header_row_idx'] + 1, raw_df.shape[0]):
                product_num = str(raw_df.iat[row_idx, 0] if raw_df.shape[1] > 0 else '').strip()
                if not product_num or product_num.lower() in ['nan', 'none', 'null']:
                    continue

                if product_num not in valid_product_numbers:
                    unmatched_products.append(product_num)
                    continue

                for col_idx, row_date in date_columns:
                    quantity = parse_quantity(raw_df.iat[row_idx, col_idx])
                    if row_date not in inventories_by_date:
                        inventories_by_date[row_date] = {}
                    inventories_by_date[row_date][product_num] = quantity
                    matched_products += 1

            inventories_by_date = {k: v for k, v in inventories_by_date.items() if v}
            return inventories_by_date, matched_products, unmatched_products, invalid_date_rows

        # Read and parse CSV
        raw_df = pd.read_csv(file, header=None)

        valid_product_numbers = {str(p.get('Product Number', '')) for p in products_list}

        is_wide_format = is_wide_inventory_format(raw_df)

        if is_wide_format:
            inventories_by_date, matched_products, unmatched_products, invalid_date_rows = parse_wide_inventory(raw_df, valid_product_numbers)
            df = raw_df
        else:
            df = pd.read_csv(file)

        if not is_wide_format:
            # Check for required columns (flexible column name matching)
            possible_product_cols = ['Product Number', 'Product #', 'ProductNumber', 'product_number', 'SKU']
            possible_product_name_cols = ['Product Name', 'Product Description', 'Description', 'Name', 'product_name', 'description']
            possible_quantity_cols = ['Quantity', 'Qty', 'Count', 'quantity', 'qty', 'count']
            possible_date_cols = ['Inventory Date', 'Date', 'inventory_date', 'inventory date', 'Count Date', 'count_date']

            product_col = None
            product_name_col = None
            quantity_col = None
            date_col = None

            for col in df.columns:
                if col in possible_product_cols:
                    product_col = col
                if col in possible_product_name_cols:
                    product_name_col = col
                if col in possible_quantity_cols:
                    quantity_col = col
                if col in possible_date_cols:
                    date_col = col

            if product_col is None or quantity_col is None:
                return jsonify({
                    'success': False,
                    'message': f'CSV must contain Product Number and Quantity columns. Found columns: {", ".join(map(str, df.columns))}'
                })

            if date_col is None and not inventory_date:
                return jsonify({
                    'success': False,
                    'message': 'Provide an inventory date or include an Inventory Date column in the CSV.'
                })

        default_date = normalize_date(inventory_date)
        if inventory_date and not default_date:
            return jsonify({'success': False, 'message': 'Invalid inventory date. Use YYYY-MM-DD or a valid date.'})

        if not is_wide_format:
            # Parse inventory data
            inventories_by_date = {}
            matched_products = 0
            unmatched_products = []
            invalid_date_rows = 0

            for _, row in df.iterrows():
                product_num = str(row.get(product_col, '')).strip()

                row_date = default_date
                if date_col:
                    parsed_row_date = normalize_date(row.get(date_col))
                    if parsed_row_date:
                        row_date = parsed_row_date

                if not row_date:
                    invalid_date_rows += 1
                    continue

                quantity = parse_quantity(row.get(quantity_col, ''))

                if product_num and quantity >= 0:
                    product_exists = product_num in valid_product_numbers

                    if product_exists:
                        if row_date not in inventories_by_date:
                            inventories_by_date[row_date] = {}
                        inventories_by_date[row_date][product_num] = quantity
                        matched_products += 1
                    else:
                        unmatched_products.append(product_num)

        if not inventories_by_date:
            return jsonify({
                'success': False,
                'message': 'No valid inventory rows found. Ensure dates are valid and product numbers exist in your product list.'
            })
        
        # Store inventory data
        if location not in inventory_data:
            inventory_data[location] = {}

        for save_date, inventory_map in inventories_by_date.items():
            inventory_data[location][save_date] = inventory_map
        
        print(f"Inventory saved - Location: {location}, Dates: {len(inventories_by_date)}, Matched Rows: {matched_products}")
        
        # Save to database
        save_inventory_database()
        
        # Save uploaded file as backup
        upload_backup_dir = os.path.join(backup_dir, 'inventory_uploads')
        os.makedirs(upload_backup_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        if len(inventories_by_date) == 1:
            only_date = next(iter(inventories_by_date.keys()))
            backup_filename = f'inventory_{location}_{only_date}_{timestamp}.csv'
        else:
            backup_filename = f'inventory_{location}_multi_{timestamp}.csv'
        backup_path = os.path.join(upload_backup_dir, backup_filename)
        df.to_csv(backup_path, index=False)
        
        total_items = sum(len(inv) for inv in inventories_by_date.values())
        message = f'Inventory uploaded successfully! Saved {len(inventories_by_date)} date(s) with {matched_products} matched row(s).'
        if unmatched_products:
            message += f' {len(unmatched_products)} products not found in product list.'
        if invalid_date_rows > 0:
            message += f' {invalid_date_rows} row(s) skipped due to missing/invalid date.'
        
        return jsonify({
            'success': True,
            'message': message,
            'matched_count': matched_products,
            'unmatched_count': len(unmatched_products),
            'unmatched_products': unmatched_products[:10],  # Return first 10 unmatched
            'total_items': total_items,
            'saved_dates_count': len(inventories_by_date),
            'saved_dates': sorted(list(inventories_by_date.keys())),
            'invalid_date_rows': invalid_date_rows
        })
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error uploading inventory: {str(e)}'})


@app.route('/api/inventory/sample-csv', methods=['GET'])
def download_sample_inventory_csv():
    """Generate and download a sample inventory CSV supporting multi-date upload."""
    try:
        today = datetime.now().date()
        starter_dates = [
            (today - timedelta(days=14)).strftime('%Y-%m-%d'),
            (today - timedelta(days=7)).strftime('%Y-%m-%d'),
            today.strftime('%Y-%m-%d')
        ]

        rows = [
            ['', '', ''] + starter_dates,
            ['Product #', 'Product Name', 'Quantity'] + ['' for _ in starter_dates]
        ]

        for product in products_list:
            rows.append([
                product.get('Product Number', ''),
                product.get('Product Description', ''),
                ''
            ] + ['' for _ in starter_dates])

        df = pd.DataFrame(rows)
        
        # Save to exports folder
        filename = 'sample_inventory_template.csv'
        filepath = os.path.join(export_dir, filename)
        df.to_csv(filepath, index=False)
        
        return send_file(filepath, as_attachment=True, download_name=filename)
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error generating sample CSV: {str(e)}'})


@app.route('/favicon.ico')
def favicon():
    """Return empty response for favicon to prevent 404 errors"""
    return '', 204


# HTML Template
HTML_TEMPLATE = '''
<!DOCTYPE html>
<html>
<head>
    <title>Inventory Control 3</title>
    <style>
        * {
            margin: 0;
            padding: 0;
            box-sizing: border-box;
        }
        
        body {
            font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            padding: 20px;
        }
        
        .container {
            max-width: 1400px;
            margin: 0 auto;
            background: white;
            border-radius: 15px;
            box-shadow: 0 10px 40px rgba(0,0,0,0.3);
            overflow: hidden;
        }
        
        .header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 30px;
            text-align: center;
        }
        
        .header h1 {
            font-size: 2.5em;
            margin-bottom: 10px;
        }
        
        .header p {
            font-size: 1.1em;
            opacity: 0.9;
        }
        
        .tabs {
            display: flex;
            background: #f8f9fa;
            border-bottom: 2px solid #dee2e6;
        }
        
        .tab {
            flex: 1;
            padding: 20px;
            text-align: center;
            cursor: pointer;
            border: none;
            background: none;
            font-size: 1.1em;
            font-weight: 600;
            color: #6c757d;
            transition: all 0.3s;
        }
        
        .tab:hover {
            background: #e9ecef;
            color: #495057;
        }
        
        .tab.active {
            color: #667eea;
            border-bottom: 3px solid #667eea;
            background: white;
        }
        
        .tab-content {
            display: none;
            padding: 30px;
        }
        
        .tab-content.active {
            display: block;
        }
        
        .location-selector {
            display: flex;
            gap: 20px;
            margin-bottom: 30px;
            justify-content: center;
        }
        
        .location-option {
            display: flex;
            align-items: center;
            gap: 10px;
            padding: 15px 30px;
            border: 2px solid #dee2e6;
            border-radius: 10px;
            cursor: pointer;
            transition: all 0.3s;
        }
        
        .location-option:hover {
            border-color: #667eea;
            background: #f8f9fa;
        }
        
        .location-option input[type="radio"]:checked + label {
            color: #667eea;
            font-weight: bold;
        }
        
        .date-selector {
            display: flex;
            gap: 15px;
            align-items: center;
            margin-bottom: 30px;
            justify-content: center;
        }
        
        .date-selector input {
            padding: 12px;
            border: 2px solid #dee2e6;
            border-radius: 8px;
            font-size: 1em;
        }
        
        .btn {
            padding: 12px 30px;
            border: none;
            border-radius: 8px;
            cursor: pointer;
            font-size: 1em;
            font-weight: 600;
            transition: all 0.3s;
        }
        
        .btn-primary {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
        }
        
        .btn-primary:hover {
            transform: translateY(-2px);
            box-shadow: 0 5px 15px rgba(102, 126, 234, 0.4);
        }
        
        .btn-secondary {
            background: #6c757d;
            color: white;
        }
        
        .btn-secondary:hover {
            background: #5a6268;
        }
        
        .btn-danger {
            background: #dc3545;
            color: white;
        }
        
        .btn-danger:hover {
            background: #c82333;
        }
        
        .btn-success {
            background: #28a745;
            color: white;
        }
        
        .btn-success:hover {
            background: #218838;
        }
        
        .search-box {
            width: 100%;
            padding: 15px;
            margin-bottom: 20px;
            border: 2px solid #dee2e6;
            border-radius: 8px;
            font-size: 1em;
        }
        
        .search-box:focus {
            outline: none;
            border-color: #667eea;
        }
        
        .product-table {
            width: 100%;
            border-collapse: collapse;
            margin-top: 20px;
            background: white;
            border-radius: 8px;
            overflow: hidden;
            box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        }
        
        .product-table th {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 12px 10px;
            text-align: left;
            font-weight: 600;
            font-size: 0.9em;
        }
        
        .product-table td {
            padding: 8px 10px;
            border-bottom: 1px solid #dee2e6;
            font-size: 0.9em;
        }
        
        .product-table tr:hover {
            background: #f8f9fa;
        }
        
        .category-section {
            margin-bottom: 30px;
            border: 2px solid #dee2e6;
            border-radius: 10px;
            overflow: hidden;
            background: white;
            box-shadow: 0 2px 8px rgba(0,0,0,0.1);
        }
        
        .category-header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 12px 20px;
            font-size: 1.1em;
            font-weight: bold;
            text-align: center;
        }
        
        .category-table {
            width: 100%;
            border-collapse: collapse;
        }
        
        .category-table thead th {
            background: #f1f3f5;
            color: #495057;
            padding: 10px 8px;
            text-align: left;
            font-weight: 600;
            border-bottom: 2px solid #dee2e6;
            font-size: 0.85em;
        }
        
        .category-table tbody td {
            padding: 6px 8px;
            border-bottom: 1px solid #e9ecef;
            font-size: 0.85em;
        }
        
        .category-table tbody tr:hover {
            background: #f8f9fa;
        }
        
        .categories-container {
            max-height: 65vh;
            overflow-y: auto;
            padding: 20px;
            background: #f8f9fa;
            border-radius: 10px;
        }
        
        .quantity-input {
            width: 70px;
            padding: 6px;
            border: 2px solid #dee2e6;
            border-radius: 5px;
            text-align: center;
            font-size: 0.9em;
        }
        
        .inventory-controls-panel {
            background: white;
            padding: 20px;
            border-radius: 10px;
            margin: 20px 0;
            box-shadow: 0 2px 10px rgba(0,0,0,0.1);
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 15px;
        }
        
        .control-group {
            display: flex;
            flex-direction: column;
            gap: 8px;
        }
        
        .control-group label {
            font-weight: 600;
            color: #495057;
            font-size: 0.9em;
        }
        
        .control-group select {
            padding: 8px 12px;
            border: 2px solid #dee2e6;
            border-radius: 6px;
            font-size: 0.95em;
            background: white;
            cursor: pointer;
        }
        
        .control-group select:focus {
            outline: none;
            border-color: #667eea;
        }
        
        .edit-btn {
            background: #17a2b8;
            color: white;
            border: none;
            padding: 4px 8px;
            border-radius: 4px;
            cursor: pointer;
            font-size: 0.8em;
            margin-left: 5px;
        }
        
        .edit-btn:hover {
            background: #138496;
        }
        
        .row-controls {
            display: flex;
            gap: 5px;
            align-items: center;
        }
        
        /* Print Styles */
        @media print {
            .tabs, .btn, .location-selector, .date-selector, 
            .inventory-controls-panel, #statusMessage, .edit-btn, 
            .row-controls, .search-box {
                display: none !important;
            }
            
            body {
                font-size: 5pt;
                margin: 0;
                padding: 0;
            }
            
            .tab-content {
                display: block !important;
            }
            
            #inventory {
                display: block !important;
            }
            
            .categories-container {
                max-height: none !important;
                overflow: visible !important;
                padding: 0 !important;
                background: white !important;
                columns: 5;
                column-gap: 4px;
                column-fill: auto;
            }
            
            .category-section {
                page-break-inside: avoid;
                break-inside: avoid;
                margin-bottom: 2px;
                display: inline-block;
                width: 100%;
            }
            
            .category-header {
                font-size: 6pt;
                padding: 0.5px 2px;
                background: #e9ecef !important;
                color: black !important;
                font-weight: bold;
                margin-bottom: 0.5px;
                -webkit-print-color-adjust: exact;
                print-color-adjust: exact;
            }
            
            .category-table {
                font-size: 4.5pt;
                width: 100%;
                border-collapse: collapse;
            }
            
            .category-table thead {
                display: none;
            }
            
            .category-table tbody td {
                padding: 0px 1px;
                font-size: 4pt;
                border: 0.5pt solid #ddd;
                line-height: 1;
                overflow: hidden;
                text-overflow: ellipsis;
                white-space: nowrap;
                max-width: 50px;
            }
            
            /* Limit item description to ~20 characters */
            .category-table tbody td:first-child {
                max-width: 40px;
            }
            
            .category-table tbody tr {
                height: 8pt;
            }
            
            .quantity-input {
                width: 20px;
                padding: 0;
                font-size: 5pt;
                border: 0.5pt solid #000;
                height: 7pt;
            }
            
            .print-header {
                display: block !important;
                text-align: center;
                margin-bottom: 3px;
                border-bottom: 0.5pt solid #000;
                padding-bottom: 1px;
            }
            
            .print-header h2 {
                margin: 0 0 1px 0;
                font-size: 8pt;
            }
            
            .print-info {
                display: flex !important;
                justify-content: space-between;
                font-size: 5pt;
                margin: 0;
                font-weight: bold;
            }
            
            @page {
                size: letter;
                margin: 0.2in 0.15in;
            }
            
            /* Force specific column widths */
            .category-table tbody td:nth-child(1) {
                width: 50%;
            }
            
            .category-table tbody td:nth-child(2) {
                width: 30%;
            }
            
            .category-table tbody td:nth-child(3) {
                width: 20%;
                text-align: center;
            }
        }
        
        .print-header, .print-info {
            display: none;
        }
        
        /* Mobile Responsive Styles */
        @media (max-width: 768px) {
            body {
                padding: 0;
            }
            
            .container {
                border-radius: 0;
                min-height: 100vh;
            }
            
            .header {
                padding: 20px 10px;
            }
            
            .header h1 {
                font-size: 1.5em;
            }
            
            .header p {
                font-size: 0.9em;
            }
            
            .tabs {
                overflow-x: auto;
                -webkit-overflow-scrolling: touch;
            }
            
            .tab {
                padding: 15px 10px;
                font-size: 0.9em;
                min-width: 100px;
            }
            
            .tab-content {
                padding: 15px;
            }
            
            .location-selector {
                flex-direction: column;
                gap: 10px;
            }
            
            .location-option {
                width: 100%;
                justify-content: center;
            }
            
            .date-selector {
                flex-direction: column;
                gap: 10px;
            }
            
            .date-selector input,
            .date-selector button {
                width: 100%;
            }
            
            .inventory-controls-panel {
                grid-template-columns: 1fr;
                gap: 10px;
            }
            
            .btn {
                width: 100%;
                margin-bottom: 10px;
            }
            
            .categories-container {
                max-height: none;
                padding: 10px;
            }
            
            .category-section {
                margin-bottom: 20px;
            }
            
            .category-header {
                font-size: 1em;
                padding: 10px;
            }
            
            .category-table {
                font-size: 0.75em;
            }
            
            .category-table thead th {
                padding: 8px 4px;
                font-size: 0.7em;
            }
            
            .category-table tbody td {
                padding: 8px 4px;
                font-size: 0.75em;
            }
            
            .quantity-input {
                width: 60px;
                padding: 8px;
                font-size: 1em;
                touch-action: manipulation;
            }
            
            .search-box {
                padding: 12px;
                font-size: 1em;
            }
            
            .product-table {
                display: block;
                overflow-x: auto;
                -webkit-overflow-scrolling: touch;
            }
            
            .product-table thead th {
                padding: 10px 6px;
                font-size: 0.75em;
            }
            
            .product-table tbody td {
                padding: 8px 6px;
                font-size: 0.75em;
            }
            
            .inventory-list {
                grid-template-columns: 1fr;
            }
            
            .inventory-card {
                padding: 15px;
            }
            
            .card-actions {
                flex-direction: column;
            }
            
            .card-actions .btn {
                width: 100%;
            }
            
            .form-group input {
                padding: 12px;
                font-size: 1em;
            }
            
            .filter-controls {
                flex-direction: column;
            }
            
            .filter-controls select,
            .filter-controls button {
                width: 100%;
            }
            
            .edit-btn {
                padding: 6px 10px;
                font-size: 0.75em;
            }
            
            .row-controls {
                flex-direction: column;
                align-items: flex-start;
                gap: 8px;
            }
            
            .control-group select {
                padding: 10px;
                font-size: 1em;
            }
            
            /* Hide edit buttons on mobile by default */
            #showEditButtons {
                display: none;
            }
            
            .control-group label {
                font-size: 1em;
            }
        }
        
        .status-message {
            padding: 15px;
            margin: 20px 0;
            border-radius: 8px;
            display: none;
        }
        
        .status-message.success {
            background: #d4edda;
            color: #155724;
            border: 1px solid #c3e6cb;
        }
        
        .status-message.error {
            background: #f8d7da;
            color: #721c24;
            border: 1px solid #f5c6cb;
        }
        
        .inventory-list-container {
            margin-top: 20px;
        }
        
        .location-section {
            background: white;
            border: 2px solid #dee2e6;
            border-radius: 10px;
            margin-bottom: 15px;
            overflow: hidden;
        }
        
        .location-header {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 15px 20px;
            cursor: pointer;
            display: flex;
            justify-content: space-between;
            align-items: center;
            user-select: none;
        }
        
        .location-header:hover {
            background: linear-gradient(135deg, #5568d3 0%, #653a8b 100%);
        }
        
        .location-header h3 {
            margin: 0;
            font-size: 1.3em;
        }
        
        .location-badge {
            background: rgba(255, 255, 255, 0.2);
            padding: 5px 12px;
            border-radius: 15px;
            font-size: 0.9em;
        }
        
        .inventory-items-list {
            max-height: 0;
            overflow: hidden;
            transition: max-height 0.3s ease-out;
        }
        
        .inventory-items-list.expanded {
            max-height: 2000px;
            transition: max-height 0.5s ease-in;
        }
        
        .inventory-item {
            border-bottom: 1px solid #e9ecef;
            padding: 12px 20px;
            display: flex;
            justify-content: space-between;
            align-items: center;
            transition: background 0.2s;
        }
        
        .inventory-item:hover {
            background: #f8f9fa;
        }
        
        .inventory-item:last-child {
            border-bottom: none;
        }
        
        .inventory-info {
            flex: 1;
            display: grid;
            grid-template-columns: 150px 1fr;
            gap: 15px;
            align-items: center;
        }
        
        .inventory-date {
            font-weight: 600;
            color: #495057;
        }
        
        .inventory-meta {
            color: #6c757d;
            font-size: 0.95em;
        }
        
        .inventory-actions {
            display: flex;
            gap: 8px;
        }
        
        .inventory-actions button {
            padding: 6px 12px;
            font-size: 0.9em;
        }
        
        .form-group {
            margin-bottom: 20px;
        }
        
        .form-group label {
            display: block;
            margin-bottom: 8px;
            font-weight: 600;
            color: #495057;
        }
        
        .form-group input {
            width: 100%;
            padding: 12px;
            border: 2px solid #dee2e6;
            border-radius: 8px;
            font-size: 1em;
        }
        
        .form-group input:focus {
            outline: none;
            border-color: #667eea;
        }
        
        .modal {
            display: none;
            position: fixed;
            z-index: 1000;
            left: 0;
            top: 0;
            width: 100%;
            height: 100%;
            background: rgba(0,0,0,0.5);
            overflow-y: auto;
            padding: 20px 16px;
            box-sizing: border-box;
        }
        
        .modal-content {
            background: white;
            margin: 0 auto;
            padding: 30px;
            border-radius: 15px;
            max-width: 600px;
            width: min(600px, calc(100vw - 32px));
            max-height: calc(100vh - 40px);
            overflow-y: auto;
            box-sizing: border-box;
            box-shadow: 0 10px 40px rgba(0,0,0,0.3);
        }

        .modal-actions {
            position: sticky;
            bottom: 0;
            display: flex;
            gap: 10px;
            flex-wrap: wrap;
            margin-top: 18px;
            padding-top: 14px;
            background: white;
            border-top: 1px solid #e9ecef;
        }

        @media (max-width: 640px) {
            .modal {
                padding: 10px;
            }

            .modal-content {
                width: calc(100vw - 20px);
                max-height: calc(100vh - 20px);
                padding: 18px;
            }
        }
        
        .upload-area {
            border: 2px dashed #667eea;
            border-radius: 10px;
            padding: 40px;
            text-align: center;
            cursor: pointer;
            transition: all 0.3s;
        }
        
        .upload-area:hover {
            background: #f8f9fa;
            border-color: #764ba2;
        }
        
        .filter-controls {
            display: flex;
            gap: 15px;
            margin-bottom: 20px;
            flex-wrap: wrap;
        }
        
        .filter-controls select {
            padding: 10px;
            border: 2px solid #dee2e6;
            border-radius: 8px;
            font-size: 1em;
        }
    </style>
        <style>
            .report-collapsible { margin-bottom: 30px; border-radius: 10px; overflow: hidden; }
            .report-collapsible-header {
                display: flex; justify-content: space-between; align-items: center;
                padding: 16px 20px; cursor: pointer; user-select: none;
            }
            .report-collapsible-header:hover { filter: brightness(0.95); }
            .report-collapsible-body { padding: 20px; }
            .report-chevron { display: inline-block; transition: transform 0.25s ease; font-style: normal; }
            .report-chevron.open { transform: rotate(180deg); }
            .product-activity-report-shell {
                margin-top: 20px;
                max-width: 100%;
                max-height: clamp(420px, 70vh, 780px);
                overflow: auto;
                border: 1px solid #d9dce7;
                border-radius: 10px;
                background: #ffffff;
                box-shadow: inset 0 0 0 1px #f3f4f8;
            }
            .product-activity-report-table {
                width: max-content;
                min-width: 100%;
                border-collapse: separate;
                border-spacing: 0;
                background: #ffffff;
                table-layout: fixed;
            }
            .product-activity-report-table th,
            .product-activity-report-table td {
                font-size: 11px;
                line-height: 1.25;
            }
            .product-activity-report-table thead th {
                position: sticky;
                top: 0;
                z-index: 14;
                box-shadow: inset 0 -1px 0 #dee2e6;
            }
            .product-activity-report-table .sticky-col {
                position: sticky;
                z-index: 10;
            }
            .product-activity-report-table thead .sticky-col {
                z-index: 22;
            }
            .product-activity-report-table .summary-cell,
            .product-activity-report-table .dynamic-cell,
            .product-activity-report-table .dynamic-header {
                text-align: center;
            }
            .report-table-shell {
                max-width: 100%;
                max-height: clamp(360px, 65vh, 760px);
                overflow: auto;
                border: 1px solid #d9dce7;
                border-radius: 10px;
                background: #ffffff;
                box-shadow: inset 0 0 0 1px #f3f4f8;
            }
            .report-table {
                width: max-content;
                min-width: 100%;
                border-collapse: separate;
                border-spacing: 0;
                background: #ffffff;
                table-layout: auto;
            }
            .report-table th,
            .report-table td {
                font-size: 12px;
                line-height: 1.25;
            }
            .report-table thead th {
                position: sticky;
                top: 0;
                z-index: 6;
                background: var(--report-header-bg, #3949ab);
                color: var(--report-header-color, #ffffff);
                box-shadow: inset 0 -1px 0 #dee2e6;
            }
            @media (max-width: 768px) {
                .product-activity-report-shell {
                    max-height: 60vh;
                }
                .product-activity-report-table th,
                .product-activity-report-table td {
                    font-size: 10px;
                }
                .report-table-shell {
                    max-height: 58vh;
                }
                .report-table th,
                .report-table td {
                    font-size: 11px;
                }
            }
        </style>
    </head>

</head>
<body>
    <div class="container">
        <div class="header">
            <h1>&#127978; Inventory Control 3</h1>
            <p>Multi-Location Inventory Management</p>
        </div>
        
        <div class="tabs">
            <button class="tab active" onclick="showTab('inventory', event)">Enter Inventory</button>
            <button class="tab" onclick="showTab('saved', event)">Saved Inventories</button>
            <button class="tab" onclick="showTab('estimate', event)">Estimated vs Actual</button>
            <button class="tab" onclick="showTab('orders', event)">Orders</button>
            <button class="tab" onclick="showTab('products', event)">Manage Products</button>
            <button class="tab" onclick="showTab('forecast', event)">Forecast</button>
            <button class="tab" onclick="showTab('reports', event)">Reports</button>
            <button class="tab" onclick="showTab('analytics', event)">&#129302; Analytics</button>
            <button class="tab" onclick="showTab('usagehistory', event)">&#128200; Usage History</button>
        </div>
        
        <!-- Enter Inventory Tab -->
        <div id="inventory" class="tab-content active">
            <div class="location-selector">
                <div class="location-option">
                    <input type="radio" name="location" id="kingsville" value="Kingsville" checked>
                    <label for="kingsville">&#128205; Kingsville</label>
                </div>
                <div class="location-option">
                    <input type="radio" name="location" id="alice" value="Alice">
                    <label for="alice">&#128205; Alice</label>
                </div>
            </div>
            
            <div class="date-selector">
                <label for="inventoryDate">Select Date:</label>
                <input type="date" id="inventoryDate" />
                <button class="btn btn-secondary" onclick="setToday()">Today</button>
            </div>
            
            <!-- Inventory Controls Panel -->
            <div class="inventory-controls-panel">
                <div class="control-group">
                    <label for="searchBox">&#128269; Search:</label>
                    <input type="text" class="search-box" id="searchBox" placeholder="Search products..." onkeyup="filterProducts()">
                </div>
                
                <div class="control-group">
                    <label for="sortBy">&#128202; Sort By:</label>
                    <select id="sortBy" onchange="applySortAndDisplay()">
                        <option value="csv-order">CSV Order (Row Numbers)</option>
                        <option value="category">By Category</option>
                        <option value="product-name">By Product Name</option>
                        <option value="product-number">By Product Number</option>
                    </select>
                </div>
                
                <div class="control-group">
                    <label for="viewMode">&#128065; View:</label>
                    <select id="viewMode" onchange="applySortAndDisplay()">
                        <option value="list">Single List View (Shows Row Order)</option>
                        <option value="categorized">Categorized View (Groups by Category)</option>
                    </select>
                </div>
                
                <div class="control-group">
                    <label>
                        <input type="checkbox" id="showEditButtons" onchange="toggleEditButtons()" checked>
                        Show Edit Buttons
                    </label>
                </div>
            </div>

            <div style="text-align: center; margin: 20px 0;">
                <button class="btn btn-primary" onclick="saveInventory()">&#128190; Save Inventory</button>
                <button class="btn btn-secondary" onclick="loadInventory()">&#128194; Load Inventory</button>
                <button class="btn btn-success" onclick="printInventory()">&#128424; Print</button>
            </div>
            
            <div id="statusMessage" class="status-message"></div>
            
            <!-- Print Header (hidden on screen, visible in print) -->
            <div class="print-header">
                <h2>INVENTORY COUNT SHEET</h2>
                <div class="print-info">
                    <span>Location: <span id="printLocation"></span></span>
                    <span>Date: <span id="printDate"></span></span>
                </div>
            </div>
            
            <div class="categories-container" id="categoriesContainer">
                <!-- Categories will be dynamically generated here -->
            </div>
        </div>
        
        <!-- Saved Inventories Tab -->
        <div id="saved" class="tab-content">
            <h2>Saved Inventories</h2>
            
            <!-- Upload Inventory Section -->
            <div style="background: #f8f9fa; padding: 20px; border-radius: 10px; margin-bottom: 30px; border-left: 5px solid #667eea;">
                <h3 style="margin-top: 0;">&#128228; Upload Inventory from CSV</h3>
                <p style="margin-bottom: 15px; color: #6c757d;">Upload a CSV file with Product Number and Quantity. Include <strong>Inventory Date</strong> per row to save multiple days in one upload.</p>
                
                <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin-bottom: 15px;">
                    <div>
                        <label for="uploadLocation" style="display: block; margin-bottom: 5px; font-weight: 600;">Location:</label>
                        <select id="uploadLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px; font-size: 1em;">
                            <option value="Kingsville">Kingsville</option>
                            <option value="Alice">Alice</option>
                        </select>
                    </div>
                    
                    <div>
                        <label for="uploadInventoryDate" style="display: block; margin-bottom: 5px; font-weight: 600;">Inventory Date:</label>
                        <input type="date" id="uploadInventoryDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px; font-size: 1em;" />
                        <small style="color: #6c757d;">Optional if your CSV has an Inventory Date column.</small>
                    </div>
                </div>
                
                <div style="margin-bottom: 15px;">
                    <label for="uploadInventoryCSV" class="btn btn-primary" style="cursor: pointer; display: inline-block;">&#128193; Select CSV File(s)</label>
                    <input type="file" id="uploadInventoryCSV" accept=".csv" multiple style="display: none;" onchange="uploadInventoryCSV()">
                    <a href="/api/inventory/sample-csv" class="btn btn-success" style="display: inline-block; text-decoration: none; margin-left: 10px;">&#11015; Download Sample Template</a>
                    <span id="selectedFileName" style="margin-left: 15px; color: #6c757d; font-style: italic;"></span>
                </div>
                
                <div id="uploadStatus" style="padding: 10px; border-radius: 5px; margin-top: 10px; display: none;"></div>
                
                <details style="margin-top: 15px;">
                    <summary style="cursor: pointer; font-weight: 600; color: #667eea;">&#8505; CSV Format Requirements</summary>
                    <div style="margin-top: 10px; padding: 15px; background: white; border-radius: 5px;">
                        <p style="margin: 5px 0;"><strong>Wide spreadsheet format:</strong></p>
                        <ul style="margin: 10px 0; padding-left: 20px;">
                            <li><strong>Row 1:</strong> starting at column D, each cell is an inventory date</li>
                            <li><strong>Row 2:</strong> A = Product #, B = Product Name, C = Quantity, D+ = date columns</li>
                            <li><strong>Rows 3+:</strong> one product per row, quantities entered under each date column</li>
                            <li><strong>Column A</strong> must match a product number in your product list</li>
                        </ul>
                        <p style="margin: 10px 0;"><strong>Example CSV (wide multi-date):</strong></p>
                        <pre style="background: #f8f9fa; padding: 10px; border-radius: 5px; overflow-x: auto;">,,,2026-03-09,2026-03-16,2026-03-23
Product #,Product Name,Quantity,,,
12345,Coca-Cola 12oz,,12,10,8
67890,Pepsi 20oz,,28,25,22</pre>
                        <p style="margin: 5px 0; font-size: 0.9em;"><em>The sample template starts with 3 weekly date columns. Add more dates to the right anytime.</em></p>
                        <p style="margin: 10px 0; color: #0c5460; background: #d1ecf1; padding: 10px; border-radius: 5px;">
                            <strong>&#128161; Tip:</strong> Click the "Download Sample Template" button above to get a CSV file pre-filled with all your products in the correct order. Just add quantities and upload!
                        </p>
                        <p style="margin: 10px 0; color: #856404; background: #fff3cd; padding: 10px; border-radius: 5px;">
                            <strong>Note:</strong> Only products that exist in your product list will be imported. Products not found will be reported.
                        </p>
                    </div>
                </details>
            </div>
            
            <h3 style="margin-top: 30px;">&#128203; Saved Inventories List</h3>
            <div class="filter-controls">
                <button class="btn btn-secondary" onclick="loadInventoriesList()">&#128260; Refresh</button>
                <button class="btn btn-secondary" onclick="toggleAllLocations()">&#128194; Expand/Collapse All</button>
            </div>
            
            <div id="inventoriesList" class="inventory-list-container"></div>
        </div>

        <!-- Estimated vs Actual Tab -->
        <div id="estimate" class="tab-content">
            <h2>Expected On Hand Inventory</h2>
            <p style="color: #6c757d; margin-bottom: 18px;">Estimate what inventory you should have on hand for a selected date using: last real count + receipts since count - estimated depletion.</p>

            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 15px; margin-bottom: 16px;">
                <div class="form-group">
                    <label for="estimateLocation">Location:</label>
                    <select id="estimateLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                        <option value="Kingsville">Kingsville</option>
                        <option value="Alice">Alice</option>
                    </select>
                </div>
                <div class="form-group">
                    <label for="estimateReportDate">Inventory Date:</label>
                    <input type="date" id="estimateReportDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                </div>
                <div class="form-group">
                    <label for="estimateLookbackDays">Lookback Days:</label>
                    <input type="number" id="estimateLookbackDays" min="14" max="365" value="56" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                </div>
            </div>

            <div style="margin-bottom: 16px; display: flex; gap: 10px; flex-wrap: wrap;">
                <button class="btn btn-primary" onclick="generateEstimateVsActualReport()">&#128202; Run Expected On Hand Report</button>
                <button class="btn btn-secondary" onclick="exportEstimateVsActualCSV()" id="exportEstimateBtn" style="display:none;">&#128229; Export CSV</button>
                <label style="display:flex; align-items:center; gap:8px; padding:0 4px; color:#495057; font-weight:600;">
                    <input type="checkbox" id="estimateShowZeroRows" onchange="handleEstimateShowZeroRowsToggle()">
                    Show zero rows
                </label>
            </div>

            <div id="estimateStatus" style="display:none; padding: 10px; border-radius: 8px; margin-bottom: 14px;"></div>
            <div id="estimateSummary"></div>
            <div id="estimateContent"></div>
            <div id="estimateTransferContent" style="margin-top: 18px;"></div>
        </div>
        
        <!-- Manage Products Tab -->
        <div id="products" class="tab-content">
            <h2>Product List Management</h2>
            
            <div style="margin-bottom: 30px;">
                <button class="btn btn-primary" onclick="showAddProductForm()">&#10133; Add Product</button>
                <button class="btn btn-secondary" onclick="viewProductHistory()">&#128220; View History</button>
                <label for="uploadCSV" class="btn btn-success" style="cursor: pointer;">&#128228; Upload CSV</label>
                <input type="file" id="uploadCSV" accept=".csv" style="display: none;" onchange="uploadCSV()">
            </div>
            
            <div style="background: #e8f4fd; padding: 15px; border-radius: 10px; margin-bottom: 20px; border-left: 5px solid #2196f3;">
                <h4 style="margin-top: 0; color: #1976d2;">&#128161; Case Count Feature</h4>
                <p style="margin: 5px 0; color: #424242;">
                    <strong>Case Count checkbox:</strong> Use this to mark products that should NOT be multiplied by package size when importing invoices.
                </p>
                <p style="margin: 5px 0; color: #424242;">
                    &#10004; <strong>Checked (Case Count):</strong> Invoice quantity stays as-is (e.g., 5 cases = 5)<br>
                    &#10006; <strong>Unchecked (Regular):</strong> Invoice quantity multiplied by package size (e.g., 5 cases &#215; 6 units = 30)
                </p>
            </div>

            <div style="margin-bottom: 24px; background: #f3f9ef; padding: 20px; border-radius: 10px; border: 2px solid #6aa84f;">
                <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; flex-wrap: wrap;">
                    <div>
                        <h3 style="margin: 0; color: #3d6d1e;">Review Unassigned Product Mix Items</h3>
                        <p style="color: #3d6d1e; margin: 8px 0 0 0;">Classify Unassigned items as a normal categorized product or assign them as subs linked to an existing product-mix item. Assigned subs stay grouped at the bottom under Assigned Sub.</p>
                    </div>
                    <button class="btn" style="background: #6aa84f; color: white;" onclick="renderUnassignedReview()">
                        &#128260; Refresh Review Queue
                    </button>
                </div>

                <div id="unassignedReviewStatus" style="display: none; margin-top: 14px; padding: 10px 12px; border-radius: 8px;"></div>
                <div id="unassignedReviewSummary" style="display: none; margin-top: 14px; padding: 12px 14px; border-radius: 8px; background: #e9f5df; color: #3d6d1e;"></div>
                <div id="unassignedReviewList" style="margin-top: 18px;">
                    <p style="color: #999; margin: 0;">No Unassigned products need review right now.</p>
                </div>
            </div>
            
            <div id="addProductForm" style="display: none; background: #f8f9fa; padding: 20px; border-radius: 10px; margin-bottom: 20px;">
                <h3>Add New Product</h3>
                <div class="form-group">
                    <label for="newProductNum">Product Number:</label>
                    <input type="text" id="newProductNum" />
                </div>
                <div class="form-group">
                    <label for="newDescription">Description:</label>
                    <input type="text" id="newDescription" />
                </div>
                <div class="form-group">
                    <label for="newBrand">Brand:</label>
                    <input type="text" id="newBrand" />
                </div>
                <div class="form-group">
                    <label for="newPackageSize">Package Size:</label>
                    <input type="text" id="newPackageSize" />
                </div>
                <div class="form-group">
                    <label for="newGroupName">Category/Group Name:</label>
                    <input type="text" id="newGroupName" placeholder="e.g., BEVERAGES, SNACKS" />
                </div>
                <div class="form-group">
                    <label for="insertPosition">Insert at Position #:</label>
                    <input type="number" id="insertPosition" min="1" placeholder="Leave blank to add at end" />
                    <small style="display: block; color: #6c757d; margin-top: 5px;">Enter row number where you want to insert this product (1 = first position)</small>
                </div>
                <button class="btn btn-primary" onclick="addProduct()">Save Product</button>
                <button class="btn btn-secondary" onclick="hideAddProductForm()">Cancel</button>
            </div>
            
            <label for="productSearchBox" style="display: none;">Search Products</label>
            <input type="text" class="search-box" id="productSearchBox" placeholder="&#128269; Search products..." onkeyup="filterProductList()">
            
            <table class="product-table" id="productManagementTable">
                <thead>
                    <tr>
                        <th style="width: 50px;">#</th>
                        <th>Category</th>
                        <th>Sub For</th>
                        <th>Product #</th>
                        <th>Description</th>
                        <th>Brand</th>
                        <th>Package Size</th>
                        <th style="width: 110px;" title="Mark as Case Count (won't multiply by package size on invoice import)">Case Count</th>
                        <th>Actions</th>
                    </tr>
                </thead>
                <tbody id="productManagementTableBody">
                </tbody>
            </table>

            <div id="productEditorModal" class="modal">
                <div class="modal-content">
                    <div style="display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 18px;">
                        <div>
                            <h3 id="productEditorTitle" style="margin: 0;">Edit Product</h3>
                            <p id="productEditorSubtitle" style="margin: 6px 0 0 0; color: #6c757d;">Update category, details, and sub assignment.</p>
                        </div>
                        <button class="btn btn-secondary" onclick="closeProductEditorModal()">Close</button>
                    </div>

                    <div class="form-group">
                        <label for="editorProductNumber">Product Number:</label>
                        <input type="text" id="editorProductNumber" readonly />
                    </div>
                    <div class="form-group">
                        <label for="editorDescription">Description:</label>
                        <input type="text" id="editorDescription" />
                    </div>
                    <div class="form-group">
                        <label for="editorBrand">Brand:</label>
                        <input type="text" id="editorBrand" />
                    </div>
                    <div class="form-group">
                        <label for="editorPackageSize">Package Size:</label>
                        <input type="text" id="editorPackageSize" />
                    </div>
                    <div class="form-group">
                        <label for="editorClassification">Classification:</label>
                        <select id="editorClassification" onchange="toggleProductEditorClassification()" style="width: 100%; padding: 12px; border: 2px solid #dee2e6; border-radius: 8px; font-size: 1em;">
                            <option value="categorized">Categorized Item</option>
                            <option value="sub">Assigned Sub</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label for="editorGroupName">Category/Group Name:</label>
                        <select id="editorGroupName" style="width: 100%; padding: 12px; border: 2px solid #dee2e6; border-radius: 8px; font-size: 1em;"></select>
                    </div>
                    <div class="form-group" id="editorSubParentWrap" style="display: none;">
                        <label for="editorSubParent">Sub Parent Product:</label>
                        <select id="editorSubParent" style="width: 100%; padding: 12px; border: 2px solid #dee2e6; border-radius: 8px; font-size: 1em;"></select>
                        <small style="display: block; color: #6c757d; margin-top: 5px;">Each sub points to one parent item. A parent item can have multiple subs.</small>
                    </div>
                    <div id="productEditorStatus" style="display: none; margin-top: 14px; padding: 10px 12px; border-radius: 8px;"></div>
                    <div class="modal-actions">
                        <button class="btn btn-primary" onclick="saveProductEditorChanges()">Save Changes</button>
                        <button class="btn btn-secondary" onclick="closeProductEditorModal()">Cancel</button>
                    </div>
                </div>
            </div>
        </div>
        
        <!-- Orders Tab -->
        <div id="orders" class="tab-content">
            <h2>Order Management</h2>
            
            <div style="background: #f8f9fa; padding: 20px; border-radius: 10px; margin-bottom: 20px;">
                <h3>Order Schedule:</h3>
                <p><strong>Kingsville:</strong> Sunday, Tuesday, Thursday</p>
                <p><strong>Alice:</strong> Sunday, Wednesday</p>
            </div>
            
            <div style="background: #fff3cd; padding: 20px; border-radius: 10px; margin-bottom: 20px; border-left: 5px solid #ffc107;">
                <h3 style="margin-top: 0;">&#128230; Understanding Package Sizes & Inventory Units</h3>
                <p style="margin: 0 0 10px 0;"><strong>Important:</strong> All inventory quantities represent full units based on the Package Size:</p>
                <ul style="margin: 5px 0; padding-left: 20px;">
                    <li><strong>60 EA</strong> → Inventory of 1 = 1 unit of 60 items</li>
                    <li><strong>4/5 LB</strong> → Inventory of 1 = 1 unit (4 pieces at 5 lbs each)</li>
                    <li><strong>12/6/3.5 OZ</strong> → Inventory of 1 = 1 unit (12 cases with 6 items per case at 3.5 oz each)</li>
                </ul>
                <p style="margin: 10px 0 0 0; font-style: italic;">When entering inventory, always count complete units as shown in the Package Size column.</p>
            </div>
            
            <div style="margin-bottom: 30px;">
                <h3>Upload Order Estimate</h3>
                <div class="form-group">
                    <label for="orderLocation">Location:</label>
                    <select id="orderLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                        <option value="Kingsville">Kingsville</option>
                        <option value="Alice">Alice</option>
                    </select>
                </div>
                <div class="form-group">
                    <label for="orderDate">Order Date:</label>
                    <input type="date" id="orderDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                </div>
                <label for="uploadOrderCSV" class="btn btn-success" style="cursor: pointer; display: inline-block;">&#128228; Upload Order CSV</label>
                <input type="file" id="uploadOrderCSV" accept=".csv" style="display: none;" onchange="uploadOrderCSV()">
            </div>
            
            <!-- Upload Invoice from Food Provider -->
            <div style="background: #e8f5e9; padding: 20px; border-radius: 10px; margin-bottom: 30px; border-left: 5px solid #4caf50;">
                <h3 style="margin-top: 0;">&#128179; Import Invoice from Food Provider</h3>
                <p style="margin-bottom: 15px; color: #2e7d32;">Upload your delivery invoice CSV to automatically record what was received.</p>
                
                <!-- Toggle between Single and Bulk Upload -->
                <div style="margin-bottom: 20px;">
                    <button class="btn" style="background: #4caf50; color: white; margin-right: 10px;" onclick="showSingleUpload()">
                        &#128206; Single Invoice
                    </button>
                    <button class="btn" style="background: #2196f3; color: white;" onclick="showBulkUpload()">
                        &#128196; Bulk Upload (Up to 20)
                    </button>
                </div>
                
                <!-- Single Upload Section -->
                <div id="singleUploadSection" style="display: block;">
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin-bottom: 15px;">
                        <div>
                            <label for="invoiceLocation" style="display: block; margin-bottom: 5px; font-weight: 600;">Location:</label>
                            <select id="invoiceLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px; font-size: 1em;">
                                <option value="Kingsville">Kingsville</option>
                                <option value="Alice">Alice</option>
                            </select>
                        </div>
                        
                        <div>
                            <label for="deliveryDate" style="display: block; margin-bottom: 5px; font-weight: 600;">Delivery Date:</label>
                            <input type="date" id="deliveryDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px; font-size: 1em;" />
                        </div>
                    </div>
                    
                    <div style="margin-bottom: 15px;">
                        <label for="uploadInvoiceCSV" class="btn btn-success" style="cursor: pointer; display: inline-block;">&#128206; Select Invoice CSV</label>
                        <input type="file" id="uploadInvoiceCSV" accept=".csv" style="display: none;" onchange="uploadInvoiceCSV()">
                        <span id="invoiceFileName" style="margin-left: 15px; color: #2e7d32; font-style: italic;"></span>
                    </div>
                    
                    <div id="invoiceUploadStatus" style="padding: 10px; border-radius: 5px; margin-top: 10px; display: none;"></div>
                </div>
                
                <!-- Bulk Upload Section -->
                <div id="bulkUploadSection" style="display: none;">
                    <p style="color: #1976d2; margin-bottom: 15px;"><strong>&#128161; Bulk Upload:</strong> Add up to 20 invoices at once. Each invoice can have its own delivery date.</p>
                    
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin-bottom: 15px;">
                        <div>
                            <label for="bulkInvoiceLocation" style="display: block; margin-bottom: 5px; font-weight: 600;">Location (All Invoices):</label>
                            <select id="bulkInvoiceLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px; font-size: 1em;">
                                <option value="Kingsville">Kingsville</option>
                                <option value="Alice">Alice</option>
                            </select>
                        </div>
                    </div>
                    
                    <div style="background: white; padding: 15px; border-radius: 8px; margin-bottom: 15px;">
                        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 15px;">
                            <h4 style="margin: 0;">Invoice List (<span id="invoiceCount">0</span>/20)</h4>
                            <button class="btn btn-success" onclick="document.getElementById('bulkFileInput').click()">
                                &#10010; Add Invoice
                            </button>
                            <input type="file" id="bulkFileInput" accept=".csv" multiple style="display: none;" onchange="addBulkInvoices(this)">
                        </div>
                        
                        <div id="bulkInvoiceList" style="max-height: 400px; overflow-y: auto;">
                            <p style="color: #999; text-align: center; padding: 20px;">No invoices added yet. Click "Add Invoice" to get started.</p>
                        </div>
                    </div>
                    
                    <div style="text-align: center;">
                        <button class="btn" style="background: #2196f3; color: white; font-size: 1.1em; padding: 12px 30px;" onclick="processBulkUpload()">
                            &#128640; Upload All Invoices
                        </button>
                        <button class="btn btn-secondary" onclick="clearBulkInvoices()" style="margin-left: 10px;">
                            &#128465; Clear All
                        </button>
                    </div>
                    
                    <div id="bulkUploadStatus" style="padding: 15px; border-radius: 5px; margin-top: 15px; display: none;"></div>
                </div>
                
                <details style="margin-top: 15px;">
                    <summary style="cursor: pointer; font-weight: 600; color: #2e7d32;">&#8505; Invoice Format Requirements</summary>
                    <div style="margin-top: 10px; padding: 15px; background: white; border-radius: 5px;">
                        <p style="margin: 5px 0;"><strong>Required columns:</strong></p>
                        <ul style="margin: 10px 0; padding-left: 20px;">
                            <li><strong>ProductNumber</strong> - Must match products in your inventory</li>
                            <li><strong>QtyShip</strong> - Quantity shipped/delivered</li>
                        </ul>
                        <p style="margin: 10px 0;"><strong>Optional columns (for reference):</strong></p>
                        <ul style="margin: 10px 0; padding-left: 20px;">
                            <li>ProductDescription</li>
                            <li>Product Label</li>
                            <li>PackingSize</li>
                            <li>UnitPrice</li>
                        </ul>
                        <p style="margin: 10px 0; color: #2e7d32; background: #e8f5e9; padding: 10px; border-radius: 5px;">
                            <strong>&#128161; Tip:</strong> This imports your actual delivery invoice from US Foods or your food provider. The system will match ProductNumber with your inventory and record the quantities shipped.
                        </p>
                    </div>
                </details>
            </div>
            
            <!-- Invoice Import History Section -->
            <div style="margin-bottom: 30px; background: #e7f3ff; padding: 20px; border-radius: 10px; border: 2px solid #2196f3;">
                <h3 style="margin-top: 0;">&#128221; Invoice Import History</h3>
                <p style="color: #1565c0;">View and manage all imported invoices per location. You can review details or reverse imports if needed.</p>

                <button class="btn" style="background: #2196f3; color: white; margin-bottom: 20px;" onclick="loadInvoiceHistory()">
                    &#128260; Refresh Import Log
                </button>

                <!-- Kingsville section -->
                <div style="margin-bottom: 20px;">
                    <div style="background: #1565c0; color: white; padding: 10px 16px; border-radius: 8px 8px 0 0; display: flex; align-items: center; gap: 10px;">
                        <span style="font-size: 1.1em;">&#127968;</span>
                        <strong style="font-size: 1em;">Kingsville</strong>
                        <span id="kingsvilleImportCount" style="margin-left: auto; background: rgba(255,255,255,0.25); padding: 2px 10px; border-radius: 12px; font-size: 0.85em;">0 imports</span>
                    </div>
                    <div id="invoiceHistoryKingsville" style="background: white; padding: 15px; border-radius: 0 0 8px 8px; border: 1px solid #90caf9;">
                        <p style="color: #999; margin: 0;">Click "Refresh Import Log" to load</p>
                    </div>
                </div>

                <!-- Alice section -->
                <div>
                    <div style="background: #2e7d32; color: white; padding: 10px 16px; border-radius: 8px 8px 0 0; display: flex; align-items: center; gap: 10px;">
                        <span style="font-size: 1.1em;">&#127968;</span>
                        <strong style="font-size: 1em;">Alice</strong>
                        <span id="aliceImportCount" style="margin-left: auto; background: rgba(255,255,255,0.25); padding: 2px 10px; border-radius: 12px; font-size: 0.85em;">0 imports</span>
                    </div>
                    <div id="invoiceHistoryAlice" style="background: white; padding: 15px; border-radius: 0 0 8px 8px; border: 1px solid #a5d6a7;">
                        <p style="color: #999; margin: 0;">Click "Refresh Import Log" to load</p>
                    </div>
                </div>
            </div>
            
            <div style="margin-bottom: 30px;">
                <h3>Calculate Official Order</h3>
                <p style="color: #6c757d; margin-bottom: 15px;">Formula: Official Order = Order Estimate - Current Inventory</p>
                <div class="form-group">
                    <label for="calcLocation">Location:</label>
                    <select id="calcLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                        <option value="Kingsville">Kingsville</option>
                        <option value="Alice">Alice</option>
                    </select>
                </div>
                <div class="form-group">
                    <label for="calcOrderDate">Order Date:</label>
                    <input type="date" id="calcOrderDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                </div>
                <div class="form-group">
                    <label for="calcInventoryDate">Inventory Date:</label>
                    <input type="date" id="calcInventoryDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                </div>
                <button class="btn btn-primary" onclick="calculateOrder()">&#129526; Calculate Official Order</button>
                <button class="btn btn-success" onclick="exportOfficialOrder()">&#128229; Export to CSV</button>
            </div>
            
            <div id="orderResults" style="display: none; background: #f8f9fa; padding: 20px; border-radius: 10px;">
                <h3>Order Calculation Results</h3>
                <div id="orderSummary"></div>
                <div id="orderDetails" style="max-height: 400px; overflow-y: auto; margin-top: 20px;"></div>
            </div>
        </div>

        <!-- Forecast Tab -->
        <div id="forecast" class="tab-content">
            <h2>Future Order Forecast</h2>
            <p style="color: #6c757d; margin-bottom: 15px;">Forecast upcoming order quantities from recent order history and latest inventory snapshot.</p>

            <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 15px; margin-bottom: 20px;">
                <div class="form-group">
                    <label for="forecastLocation">Location:</label>
                    <select id="forecastLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                        <option value="Kingsville">Kingsville</option>
                        <option value="Alice">Alice</option>
                    </select>
                </div>
                <div class="form-group">
                    <label for="forecastTargetDate">Target Order Date:</label>
                    <input type="date" id="forecastTargetDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                </div>
                <div class="form-group">
                    <label for="forecastLookbackDays">Lookback Days:</label>
                    <input type="number" id="forecastLookbackDays" min="14" max="365" value="56" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                </div>
            </div>

            <div style="margin-bottom: 15px;">
                <button class="btn btn-primary" onclick="generateForecast()">&#128200; Generate Forecast</button>
                <button class="btn btn-success" onclick="exportForecastCSV()" id="exportForecastBtn" style="display: none;">&#128229; Export Forecast CSV</button>
            </div>

            <div id="forecastStatus" style="display: none; padding: 10px; border-radius: 8px; margin-bottom: 12px;"></div>
            <div id="forecastContent"></div>

            <div style="background: #e8f4fd; border: 2px solid #90caf9; border-radius: 10px; padding: 15px; margin-top: 20px;">
                <h3 style="margin-top: 0; color: #1976d2;">Inter-Location Transfer Check</h3>
                <p style="color: #546e7a; margin-bottom: 12px;">Find products with surplus inventory at one location and shortages at another location.</p>

                <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin-bottom: 12px;">
                    <div>
                        <label for="transferLocationA" style="display: block; font-weight: 600; margin-bottom: 5px;">Location A:</label>
                        <select id="transferLocationA" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                            <option value="Kingsville">Kingsville</option>
                            <option value="Alice">Alice</option>
                        </select>
                    </div>
                    <div>
                        <label for="transferLocationB" style="display: block; font-weight: 600; margin-bottom: 5px;">Location B:</label>
                        <select id="transferLocationB" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                            <option value="Alice">Alice</option>
                            <option value="Kingsville">Kingsville</option>
                        </select>
                    </div>
                    <div>
                        <label for="transferAsOfDate" style="display: block; font-weight: 600; margin-bottom: 5px;">As Of Date:</label>
                        <input type="date" id="transferAsOfDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                    </div>
                    <div>
                        <label for="transferLookbackDays" style="display: block; font-weight: 600; margin-bottom: 5px;">Lookback Days:</label>
                        <input type="number" id="transferLookbackDays" min="14" max="365" value="56" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                    </div>
                </div>

                <div style="margin-bottom: 12px;">
                    <button class="btn btn-primary" onclick="analyzeTransferOpportunities()">&#128260; Analyze Transfers</button>
                    <button class="btn btn-success" onclick="exportTransferCSV()" id="exportTransferBtn" style="display: none;">&#128229; Export Transfer CSV</button>
                    <button class="btn btn-success" onclick="exportTransferGroupedCSV()" id="exportTransferGroupedBtn" style="display: none;">&#128203; Export Grouped CSV</button>
                    <button class="btn btn-secondary" onclick="clearTransferAnalysis()">Clear</button>
                </div>

                <div id="transferStatus" style="display: none; padding: 10px; border-radius: 8px; margin-bottom: 10px;"></div>
                <div id="transferContent"></div>
            </div>
        </div>
        
        <!-- Reports Tab -->
        <div id="reports" class="tab-content">
            <h2>Reports & Analytics</h2>

            <!-- Product Activity — collapsible -->
            <div class="report-collapsible" style="background: #f0f4ff; border-left: 5px solid #3949ab; margin-bottom: 30px;">
                <div class="report-collapsible-header" onclick="toggleReportCard('productActivityBody', 'productActivityChevron')" style="background: #dde3ff;">
                    <div>
                        <h3 style="margin: 0; color: #1a237e;">&#128202; Product Activity Report</h3>
                        <p style="margin: 4px 0 0 0; color: #6c757d; font-size: 0.88em;">View how many times each product was inventoried and ordered within a date range.</p>
                    </div>
                    <i id="productActivityChevron" class="report-chevron">&#9660;</i>
                </div>
                <div id="productActivityBody" class="report-collapsible-body" style="display: none;">
                    <div class="form-group">
                        <label for="reportLocation">Location:</label>
                        <select id="reportLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                            <option value="all">All Locations</option>
                            <option value="Kingsville">Kingsville</option>
                            <option value="Alice">Alice</option>
                        </select>
                    </div>
                    <div class="form-group">
                        <label for="reportStartDate">Start Date:</label>
                        <input type="date" id="reportStartDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                    </div>
                    <div class="form-group">
                        <label for="reportEndDate">End Date:</label>
                        <input type="date" id="reportEndDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                    </div>
                    <button class="btn btn-primary" onclick="generateProductActivityReport()">&#128202; Generate Product Activity Report</button>
                    <button class="btn btn-secondary" onclick="exportReportToCSV()" id="exportReportBtn" style="display: none;">&#128229; Export to CSV</button>
                    <label style="display:inline-flex; align-items:center; gap:8px; margin-left:12px; color:#495057; font-weight:600;">
                        <input type="checkbox" id="productActivityShowZeroRows" onchange="handleProductActivityShowZeroRowsToggle()">
                        Show zero rows
                    </label>
                    <div id="reportContent"></div>
                </div>
            </div>
                <!-- Weekly Usage — collapsible, closed by default -->
                <div class="report-collapsible" style="background: #eef5ff; border-left: 5px solid #1e88e5;">
                    <div class="report-collapsible-header" onclick="toggleReportCard('weeklyUsageBody', 'weeklyUsageChevron')" style="background: #ddeeff;">
                        <div>
                            <h3 style="margin: 0; color: #1e3a5f;">&#128200; Weekly Usage <small style="font-size:0.75em; color:#1e88e5;">(Sun &rarr; Following Mon, 8 Days)</small></h3>
                            <p style="margin: 4px 0 0 0; color: #6c757d; font-size: 0.88em;">Units/cases consumed per 8-day window, with 4-week rolling daily average.</p>
                        </div>
                        <i id="weeklyUsageChevron" class="report-chevron">&#9660;</i>
                    </div>
                    <div id="weeklyUsageBody" class="report-collapsible-body" style="display: none;">
                        <div class="form-group">
                            <label for="weeklyUsageLocation">Location:</label>
                            <select id="weeklyUsageLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                                <option value="Kingsville">Kingsville</option>
                                <option value="Alice">Alice</option>
                            </select>
                        </div>
                        <div class="form-group">
                            <label for="weeklyUsageStartDate">Start Date:</label>
                            <input type="date" id="weeklyUsageStartDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                        </div>
                        <div class="form-group">
                            <label for="weeklyUsageEndDate">End Date:</label>
                            <input type="date" id="weeklyUsageEndDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                        </div>
                        <button class="btn btn-primary" onclick="generateWeeklyUsageReport()">&#128200; Generate Weekly Usage</button>
                        <button class="btn btn-secondary" onclick="exportWeeklyUsageCSV()" id="exportWeeklyUsageBtn" style="display: none;">&#128229; Download Weekly CSV</button>
                        <label style="display:inline-flex; align-items:center; gap:8px; margin-left:12px; color:#495057; font-weight:600;">
                            <input type="checkbox" id="weeklyUsageShowZeroRows" onchange="handleWeeklyUsageShowZeroRowsToggle()">
                            Show zero rows
                        </label>
                        <div id="weeklyUsageContent"></div>
                    </div>
                </div>

                <!-- Price Fluctuation — collapsible, closed by default -->
                <div class="report-collapsible" style="background: #fff8e1; border-left: 5px solid #ff9800;">
                    <div class="report-collapsible-header" onclick="toggleReportCard('priceBody', 'priceChevron')" style="background: #fff0c0;">
                        <div>
                            <h3 style="margin: 0; color: #6d4c00;">&#128200; Price Fluctuation Report</h3>
                            <p style="margin: 4px 0 0 0; color: #6c757d; font-size: 0.88em;">Track unit-price jumps from imported invoices and flag irregular changes.</p>
                        </div>
                        <i id="priceChevron" class="report-chevron">&#9660;</i>
                    </div>
                    <div id="priceBody" class="report-collapsible-body" style="display: none;">
                        <div class="form-group">
                            <label for="priceReportLocation">Location:</label>
                            <select id="priceReportLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                                <option value="all">All Locations</option>
                                <option value="Kingsville">Kingsville</option>
                                <option value="Alice">Alice</option>
                            </select>
                        </div>
                        <div class="form-group">
                            <label for="priceReportStartDate">Start Date:</label>
                            <input type="date" id="priceReportStartDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                        </div>
                        <div class="form-group">
                            <label for="priceReportEndDate">End Date:</label>
                            <input type="date" id="priceReportEndDate" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                        </div>
                        <div class="form-group">
                            <label for="priceJumpThreshold">Irregular Jump Threshold (%):</label>
                            <input type="number" id="priceJumpThreshold" min="1" max="200" value="20" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                        </div>
                        <button class="btn btn-primary" onclick="generatePriceFluctuationReport()">&#128200; Analyze Price Fluctuations</button>
                        <button class="btn btn-secondary" onclick="exportPriceFluctuationCSV()" id="exportPriceReportBtn" style="display: none;">&#128229; Export Price CSV</button>
                        <div id="priceReportContent"></div>
                    </div>
                </div>

        </div>

        <!-- Analytics Tab -->
        <div id="analytics" class="tab-content">
            <h2>&#129302; Analytics</h2>
            <p style="color: #6c757d; margin-bottom: 15px;">Machine learning insights: demand trends and order impact analysis.</p>

            <!-- Sub-nav -->
            <div style="display: flex; gap: 10px; margin-bottom: 20px; border-bottom: 2px solid #dee2e6; padding-bottom: 10px;">
                <button id="analyticsSubTab-trends" onclick="showAnalyticsSubTab('trends')"
                    style="padding: 8px 20px; border-radius: 6px 6px 0 0; border: 2px solid #667eea; background: #667eea; color: white; font-weight: 600; cursor: pointer;">
                    &#128200; ML Trends
                </button>
                <button id="analyticsSubTab-impact" onclick="showAnalyticsSubTab('impact')"
                    style="padding: 8px 20px; border-radius: 6px 6px 0 0; border: 2px solid #dee2e6; background: white; color: #495057; font-weight: 600; cursor: pointer;">
                    &#128202; Order Impact
                </button>
            </div>

            <!-- ML Trends Panel -->
            <div id="analyticsTrendsPanel">
                <div style="background: #eef5ff; border: 2px solid #cfe2ff; border-radius: 10px; padding: 20px; margin-bottom: 18px;">
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px;">
                        <div class="form-group">
                            <label for="mlTrendsLocation">Location:</label>
                            <select id="mlTrendsLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                                <option value="Kingsville">Kingsville</option>
                                <option value="Alice">Alice</option>
                            </select>
                        </div>
                        <div class="form-group">
                            <label for="mlTrendsLookback">Lookback Days:</label>
                            <input type="number" id="mlTrendsLookback" min="14" max="365" value="90"
                                style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                        </div>
                    </div>
                    <div style="margin-top: 12px;">
                        <button class="btn btn-primary" onclick="runMLTrends()">&#129302; Run ML Trends</button>
                        <button class="btn btn-success" onclick="exportMLTrendsCSV()" id="exportMLTrendsBtn" style="display:none;">&#128229; Export CSV</button>
                    </div>
                    <div id="mlTrendsStatus" style="display:none; padding:10px; border-radius:8px; margin-top:12px;"></div>
                </div>
                <div id="mlTrendsSearchBar" style="display:none; margin-bottom:14px;">
                    <input type="text" id="mlTrendsSearch" placeholder="&#128269; Search by item name, group, brand..." oninput="filterAnalyticsTable('mlTrendsContent', this.value)"
                        style="width:100%; padding:10px 14px; border:2px solid #667eea; border-radius:8px; font-size:1em; box-sizing:border-box;" />
                </div>
                <div id="mlTrendsContent"></div>
            </div>

            <!-- Order Impact Panel -->
            <div id="analyticsImpactPanel" style="display:none;">
                <div style="background: #fff8e1; border: 2px solid #ffe082; border-radius: 10px; padding: 20px; margin-bottom: 18px;">
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px;">
                        <div class="form-group">
                            <label for="impactLocation">Location:</label>
                            <select id="impactLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                                <option value="Kingsville">Kingsville</option>
                                <option value="Alice">Alice</option>
                            </select>
                        </div>
                        <div class="form-group">
                            <label for="impactLookback">Lookback Days:</label>
                            <input type="number" id="impactLookback" min="14" max="365" value="90"
                                style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                        </div>
                        <div class="form-group">
                            <label for="impactDaysToCount" title="Work week: Sun-Sat. Enter days until next Sunday count (e.g. if ordering Wed, enter 4).">
                                Days Until Next Count &#8505;
                            </label>
                            <input type="number" id="impactDaysToCount" min="1" max="14" value="7"
                                style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;"
                                placeholder="e.g. 4 (Wed to Sun)" />
                        </div>
                    </div>
                    <div style="margin-top: 12px;">
                        <button class="btn btn-primary" onclick="runOrderImpact()">&#128202; Analyze Order Impact</button>
                        <button class="btn btn-success" onclick="exportOrderImpactCSV()" id="exportOrderImpactBtn" style="display:none;">&#128229; Export CSV</button>
                    </div>
                    <div id="impactStatus" style="display:none; padding:10px; border-radius:8px; margin-top:12px;"></div>
                </div>
                <div id="impactSearchBar" style="display:none; margin-bottom:14px;">
                    <input type="text" id="impactSearch" placeholder="&#128269; Search by item name, group, brand..." oninput="filterAnalyticsTable('impactContent', this.value)"
                        style="width:100%; padding:10px 14px; border:2px solid #ffe082; border-radius:8px; font-size:1em; box-sizing:border-box;" />
                </div>
                <div id="impactContent"></div>
            </div>
        </div>

        <!-- Usage History Tab -->
        <div id="usagehistory" class="tab-content">
            <h2>&#128200; Usage History</h2>
            <p style="color: #6c757d; margin-bottom: 15px;">
                Calculates usage between any two real count dates using every inventory snapshot recorded.
                No forced Sunday/Monday window required — works with 100% of your count history.
            </p>

            <div style="background: #eef5ff; padding: 20px; border-radius: 10px; border-left: 5px solid #1e88e5; margin-bottom: 20px;">
                <div style="display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 15px; margin-bottom: 15px;">
                    <div class="form-group" style="margin-bottom: 0;">
                        <label for="periodUsageLocation">Location:</label>
                        <select id="periodUsageLocation" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;">
                            <option value="Kingsville">Kingsville</option>
                            <option value="Alice">Alice</option>
                        </select>
                    </div>
                    <div class="form-group" style="margin-bottom: 0;">
                        <label for="periodUsageFrom">From Date:</label>
                        <input type="date" id="periodUsageFrom" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                    </div>
                    <div class="form-group" style="margin-bottom: 0;">
                        <label for="periodUsageTo">To Date:</label>
                        <input type="date" id="periodUsageTo" style="width: 100%; padding: 10px; border: 2px solid #dee2e6; border-radius: 8px;" />
                    </div>
                </div>
                <button class="btn btn-primary" onclick="generatePeriodUsageReport()">&#128200; Calculate Usage</button>
                <button class="btn btn-secondary" onclick="exportPeriodUsageCSV()" id="exportPeriodUsageBtn" style="display: none; margin-left: 10px;">&#128229; Download CSV</button>
                <label style="display:inline-flex; align-items:center; gap:8px; margin-left:12px; color:#495057; font-weight:600;">
                    <input type="checkbox" id="periodUsageShowZeroRows" onchange="handlePeriodUsageShowZeroRowsToggle()">
                    Show zero rows
                </label>
            </div>

            <div id="periodUsageContent"></div>
        </div>

    </div>
    
    <script>
        let currentProducts = [];
        let allInventories = [];
        let lastCalculatedOrder = null;
        let lastForecastData = null;
        let lastTransferData = null;
        let lastEstimateVsActualData = null;
        let currentEditingProductNumber = '';
        const reportZeroRowCheckboxIds = {
            productActivity: 'productActivityShowZeroRows',
            weeklyUsage: 'weeklyUsageShowZeroRows',
            periodUsage: 'periodUsageShowZeroRows',
            expectedOnHand: 'estimateShowZeroRows'
        };

        function escapeHtml(text) {
            const div = document.createElement('div');
            div.textContent = text;
            return div.innerHTML;
        }

        function getShowZeroRows(reportKey) {
            const checkboxId = reportZeroRowCheckboxIds[reportKey];
            const checkbox = checkboxId ? document.getElementById(checkboxId) : null;
            return !!(checkbox && checkbox.checked);
        }

        function handleProductActivityShowZeroRowsToggle() {
            if (currentReportData) {
                generateProductActivityReport();
            }
        }

        function handleWeeklyUsageShowZeroRowsToggle() {
            if (currentWeeklyUsageData) {
                generateWeeklyUsageReport();
            }
        }

        function handlePeriodUsageShowZeroRowsToggle() {
            if (currentPeriodUsageData) {
                generatePeriodUsageReport();
            }
        }

        function handleEstimateShowZeroRowsToggle() {
            if (lastEstimateVsActualData) {
                generateEstimateVsActualReport();
            }
        }

        function getProductByNumber(productNumber) {
            return currentProducts.find(p => String(p['Product Number']) === String(productNumber));
        }

        function isAssignedSubProduct(product) {
            return String(product?.['Group Name'] || '').trim().toUpperCase() === 'ASSIGNED SUB';
        }

        function isUnassignedProduct(product) {
            return String(product?.['Group Name'] || '').trim().toUpperCase() === 'UNASSIGNED';
        }

        function getSubParentCandidates(excludeProductNumber = '') {
            return currentProducts.filter(product => {
                const productNumber = String(product['Product Number'] || '');
                if (!productNumber || productNumber === String(excludeProductNumber || '')) {
                    return false;
                }
                if (isUnassignedProduct(product) || isAssignedSubProduct(product)) {
                    return false;
                }
                return true;
            });
        }

        function getSubParentDisplay(product) {
            const parentNumber = String(product?.['Sub Parent Product Number'] || '').trim();
            if (!parentNumber) {
                return '';
            }
            const parent = getProductByNumber(parentNumber);
            if (!parent) {
                return parentNumber;
            }
            return (parent['Product Description'] || parentNumber) + ' (' + parentNumber + ')';
        }

        function getProductMixItemHtml(product) {
            const description = escapeHtml(product['Product Description'] || '');
            const subParent = getSubParentDisplay(product);
            if (!isAssignedSubProduct(product) || !subParent) {
                return description;
            }
            return description + '<br><small style="color: #6c757d;">Sub for: ' + escapeHtml(subParent) + '</small>';
        }

        function setUnassignedReviewStatus(message, type) {
            const statusDiv = document.getElementById('unassignedReviewStatus');
            if (!statusDiv) return;
            statusDiv.textContent = message;
            statusDiv.style.display = 'block';
            if (type === 'success') {
                statusDiv.style.background = '#d4edda';
                statusDiv.style.color = '#155724';
            } else if (type === 'error') {
                statusDiv.style.background = '#f8d7da';
                statusDiv.style.color = '#721c24';
            } else {
                statusDiv.style.background = '#fff3cd';
                statusDiv.style.color = '#7a5200';
            }
        }

        function renderUnassignedReview() {
            const summary = document.getElementById('unassignedReviewSummary');
            const list = document.getElementById('unassignedReviewList');
            if (!summary || !list) return;

            const unassignedItems = currentProducts.filter(product => isUnassignedProduct(product));
            summary.style.display = 'block';
            summary.innerHTML = '<strong>' + unassignedItems.length + '</strong> Unassigned item(s) currently need review.';

            if (!unassignedItems.length) {
                list.innerHTML = '<p style="color: #999; margin: 0;">No Unassigned products need review right now.</p>';
                return;
            }

            list.innerHTML = unassignedItems.map(product => {
                const productNumber = escapeHtml(product['Product Number'] || '');
                const description = escapeHtml(product['Product Description'] || '');
                const brand = escapeHtml(product['Product Brand'] || '');
                const packageSize = escapeHtml(product['Product Package Size'] || '');
                return '<div style="background: white; border: 1px solid #d7e8c7; border-radius: 10px; padding: 14px; margin-bottom: 12px;">' +
                    '<div style="display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; flex-wrap: wrap;">' +
                        '<div>' +
                            '<div style="font-weight: 700; font-size: 1.02em; color: #2f4f1c;">' + description + '</div>' +
                            '<div style="margin-top: 6px; color: #5a6b4c; font-size: 0.92em;">#' + productNumber + ' | ' + brand + ' | ' + packageSize + '</div>' +
                        '</div>' +
                        '<div style="display: flex; gap: 8px; flex-wrap: wrap;">' +
                                '<button class="btn" style="background: #4f81bd; color: white;" onclick="openProductEditorModal(\\'' + productNumber + '\\', { classification: \\'categorized\\', forceReview: true })">Categorize Item</button>' +
                                '<button class="btn" style="background: #6aa84f; color: white;" onclick="openProductEditorModal(\\'' + productNumber + '\\', { classification: \\'sub\\', forceReview: true })">Assign As Sub</button>' +
                                '<button class="btn btn-secondary" onclick="openProductEditorModal(\\'' + productNumber + '\\', { forceReview: true })">Edit</button>' +
                        '</div>' +
                    '</div>' +
                '</div>';
            }).join('');
        }
        
        // Initialize
        document.addEventListener('DOMContentLoaded', function() {
            setToday();
            setDefaultReportDates();
            loadProducts();
            loadInventoriesList();
            loadInvoiceHistory();
        });
        
        function showTab(tabName, evt) {
            // Hide all tabs
            document.querySelectorAll('.tab-content').forEach(tab => {
                tab.classList.remove('active');
            });
            document.querySelectorAll('.tab').forEach(tab => {
                tab.classList.remove('active');
            });
            
            // Show selected tab
            document.getElementById(tabName).classList.add('active');
            if (evt && evt.target) {
                evt.target.classList.add('active');
            }
            
            // Load data if needed
            if (tabName === 'saved') {
                loadInventoriesList();
            } else if (tabName === 'products') {
                displayProductList();
                renderUnassignedReview();
            }
        }
        
        function setToday() {
            const today = new Date().toISOString().split('T')[0];
            document.getElementById('inventoryDate').value = today;
            const estimateDate = document.getElementById('estimateReportDate');
            if (estimateDate && !estimateDate.value) {
                estimateDate.value = today;
            }
            const forecastTarget = document.getElementById('forecastTargetDate');
            if (forecastTarget && !forecastTarget.value) {
                forecastTarget.value = today;
            }
            const transferAsOfDate = document.getElementById('transferAsOfDate');
            if (transferAsOfDate && !transferAsOfDate.value) {
                transferAsOfDate.value = today;
            }
        }

        function toggleReportCard(bodyId, chevronId) {
            var body = document.getElementById(bodyId);
            var chevron = document.getElementById(chevronId);
            if (!body) return;
            var isOpen = body.style.display !== 'none';
            body.style.display = isOpen ? 'none' : 'block';
            if (chevron) chevron.classList.toggle('open', !isOpen);
        }

        function ensureReportCardOpen(bodyId, chevronId) {
            var body = document.getElementById(bodyId);
            var chevron = document.getElementById(chevronId);
            if (body && body.style.display === 'none') {
                body.style.display = 'block';
                if (chevron) chevron.classList.add('open');
            }
        }

        function setDefaultReportDates() {
            var today = new Date();
            var end = today.toISOString().split('T')[0];
            var startDateObj = new Date(today);
            startDateObj.setDate(1);
            var start = startDateObj.toISOString().split('T')[0];

            var reportStart = document.getElementById('reportStartDate');
            var reportEnd = document.getElementById('reportEndDate');
            if (reportStart && !reportStart.value) reportStart.value = start;
            if (reportEnd && !reportEnd.value) reportEnd.value = end;

            var priceStart = document.getElementById('priceReportStartDate');
            var priceEnd = document.getElementById('priceReportEndDate');
            if (priceStart && !priceStart.value) priceStart.value = start;
            if (priceEnd && !priceEnd.value) priceEnd.value = end;

            var weeklyStart = document.getElementById('weeklyUsageStartDate');
            var weeklyEnd = document.getElementById('weeklyUsageEndDate');
            if (weeklyStart && !weeklyStart.value) weeklyStart.value = start;
            if (weeklyEnd && !weeklyEnd.value) weeklyEnd.value = end;
        }

        function getSelectedLocation() {
            return document.querySelector('input[name="location"]:checked').value;
        }
        
        function loadProducts() {
            console.log('Loading products...');
            // Add timestamp to prevent caching
            fetch('/api/products?t=' + new Date().getTime())
                .then(response => response.json())
                .then(data => {
                    console.log('Products loaded:', data.length, 'items');
                    console.log('First 3 products:', data.slice(0, 3));
                    currentProducts = data;
                    displayProducts();
                    renderUnassignedReview();
                })
                .catch(error => {
                    console.error('Error loading products:', error);
                    const container = document.getElementById('categoriesContainer');
                    if (container) {
                        container.innerHTML = '<div style="text-align: center; padding: 40px; color: #dc3545;"><h3>Error Loading Products</h3><p>' + error + '</p></div>';
                    }
                });
        }
        
        function displayProducts() {
            const container = document.getElementById('categoriesContainer');
            if (!container) {
                console.error('Categories container not found!');
                return;
            }
            
            container.innerHTML = '';
            
            if (!currentProducts || currentProducts.length === 0) {
                container.innerHTML = '<div style="text-align: center; padding: 40px; color: #6c757d;"><h3>No products loaded</h3><p>Please add products or upload a CSV file in the Manage Products tab.</p></div>';
                return;
            }
            
            console.log('Displaying products, total:', currentProducts.length);
            console.log('Last product:', currentProducts[currentProducts.length - 1]);
            
            const viewMode = document.getElementById('viewMode').value;
            const sortBy = document.getElementById('sortBy').value;
            const showEdit = document.getElementById('showEditButtons').checked;
            
            console.log('View Mode:', viewMode, 'Sort By:', sortBy);
            
            if (viewMode === 'list') {
                displayAsList(sortBy, showEdit);
            } else {
                displayAsCategorized(sortBy, showEdit);
            }
        }
        
        function displayAsCategorized(sortBy, showEdit) {
            const container = document.getElementById('categoriesContainer');
            
            // Preserve CSV order - track order of first appearance for each category
            const categoryOrder = [];
            const categories = {};
            
            currentProducts.forEach(product => {
                const groupName = product['Group Name'] || 'OTHER';
                if (!categories[groupName]) {
                    categories[groupName] = [];
                    categoryOrder.push(groupName); // Track order as we encounter categories
                }
                categories[groupName].push(product);
            });
            
            console.log('Categories found:', Object.keys(categories));
            
            // Only sort products within each category if user chose a sort option
            if (sortBy === 'product-name') {
                Object.keys(categories).forEach(categoryName => {
                    categories[categoryName].sort((a, b) => 
                        (a['Product Description'] || '').localeCompare(b['Product Description'] || '')
                    );
                });
            } else if (sortBy === 'product-number') {
                Object.keys(categories).forEach(categoryName => {
                    categories[categoryName].sort((a, b) => 
                        (a['Product Number'] || '').localeCompare(b['Product Number'] || '')
                    );
                });
            }
            // If sortBy is 'category' (default), maintain CSV order - no sorting needed

            const assignedSubIndex = categoryOrder.findIndex(name => String(name).trim().toUpperCase() === 'ASSIGNED SUB');
            if (assignedSubIndex >= 0) {
                const [assignedSubCategory] = categoryOrder.splice(assignedSubIndex, 1);
                categoryOrder.push(assignedSubCategory);
            }
            
            // Display each category in the order they appear in CSV
            categoryOrder.forEach(categoryName => {
                const categoryProducts = categories[categoryName];
                
                const categoryDiv = document.createElement('div');
                categoryDiv.className = 'category-section';
                
                let tableHTML = '<div class="category-header">' + categoryName.toUpperCase() + '</div>';
                tableHTML += '<table class="category-table">';
                tableHTML += '<thead><tr>';
                tableHTML += '<th style="width: 35%">Item</th>';
                tableHTML += '<th style="width: 25%">Product Size</th>';
                tableHTML += '<th style="width: 15%">Inventory</th>';
                if (showEdit) {
                    tableHTML += '<th style="width: 25%">Actions</th>';
                }
                tableHTML += '</tr></thead><tbody>';
                
                categoryProducts.forEach(product => {
                    const productNumber = String(product['Product Number'] || '');
                    tableHTML += '<tr>';
                    tableHTML += '<td>' + getProductMixItemHtml(product) + '</td>';
                    tableHTML += '<td>' + product['Product Package Size'] + '</td>';
                    tableHTML += '<td><input type="number" class="quantity-input" ';
                    tableHTML += 'id="qty_' + productNumber + '" ';
                    tableHTML += 'value="0" min="0" step="0.25" /></td>';
                    
                    if (showEdit) {
                        tableHTML += '<td class="row-controls">';
                            tableHTML += '<button class="edit-btn" onclick="openProductEditorModal(\\'' + escapeHtml(productNumber) + '\\')">&#9999; Edit</button>';
                        tableHTML += '<span style="font-size: 0.75em; color: #6c757d;">ID: ' + escapeHtml(productNumber) + '</span>';
                        tableHTML += '</td>';
                    }
                    
                    tableHTML += '</tr>';
                });
                
                tableHTML += '</tbody></table>';
                categoryDiv.innerHTML = tableHTML;
                container.appendChild(categoryDiv);
            });
        }
        
        function displayAsList(sortBy, showEdit) {
            const container = document.getElementById('categoriesContainer');
            
            // Create a copy and sort (or keep original order)
            let sortedProducts = [...currentProducts];
            
            console.log('displayAsList - sortBy:', sortBy, 'Original count:', currentProducts.length);
            
            if (sortBy === 'product-name') {
                sortedProducts.sort((a, b) => 
                    (a['Product Description'] || '').localeCompare(b['Product Description'] || '')
                );
            } else if (sortBy === 'product-number') {
                sortedProducts.sort((a, b) => 
                    (a['Product Number'] || '').localeCompare(b['Product Number'] || '')
                );
            } else if (sortBy === 'category') {
                sortedProducts.sort((a, b) => {
                    const groupA = (a['Group Name'] || 'OTHER');
                    const groupB = (b['Group Name'] || 'OTHER');
                    if (String(groupA).trim().toUpperCase() === 'ASSIGNED SUB' && String(groupB).trim().toUpperCase() !== 'ASSIGNED SUB') {
                        return 1;
                    }
                    if (String(groupB).trim().toUpperCase() === 'ASSIGNED SUB' && String(groupA).trim().toUpperCase() !== 'ASSIGNED SUB') {
                        return -1;
                    }
                    const catCompare = groupA.localeCompare(groupB);
                    if (catCompare !== 0) return catCompare;
                    return (a['Product Description'] || '').localeCompare(b['Product Description'] || '');
                });
            }
            // else if sortBy === 'csv-order', keep original order (no sorting)
            
            console.log('After sorting, count:', sortedProducts.length, 'Last item:', sortedProducts[sortedProducts.length - 1]);
            
            const categoryDiv = document.createElement('div');
            categoryDiv.className = 'category-section';
            
            let tableHTML = '<div class="category-header">ALL PRODUCTS</div>';
            tableHTML += '<table class="category-table">';
            tableHTML += '<thead><tr>';
            tableHTML += '<th style="width: 20%">Category</th>';
            tableHTML += '<th style="width: 30%">Item</th>';
            tableHTML += '<th style="width: 20%">Product Size</th>';
            tableHTML += '<th style="width: 10%">Inventory</th>';
            if (showEdit) {
                tableHTML += '<th style="width: 20%">Actions</th>';
            }
            tableHTML += '</tr></thead><tbody>';
            
            sortedProducts.forEach(product => {
                const productNumber = String(product['Product Number'] || '');
                tableHTML += '<tr>';
                tableHTML += '<td><span style="background: #e9ecef; padding: 2px 6px; border-radius: 3px; font-size: 0.75em;">' + (product['Group Name'] || 'OTHER') + '</span></td>';
                tableHTML += '<td>' + getProductMixItemHtml(product) + '</td>';
                tableHTML += '<td>' + product['Product Package Size'] + '</td>';
                tableHTML += '<td><input type="number" class="quantity-input" ';
                tableHTML += 'id="qty_' + productNumber + '" ';
                tableHTML += 'value="0" min="0" step="0.25" /></td>';
                
                if (showEdit) {
                    tableHTML += '<td class="row-controls">';
                        tableHTML += '<button class="edit-btn" onclick="openProductEditorModal(\\'' + escapeHtml(productNumber) + '\\')">&#9999; Edit</button>';
                    tableHTML += '<span style="font-size: 0.75em; color: #6c757d;">ID: ' + escapeHtml(productNumber) + '</span>';
                    tableHTML += '</td>';
                }
                
                tableHTML += '</tr>';
            });
            
            tableHTML += '</tbody></table>';
            categoryDiv.innerHTML = tableHTML;
            container.appendChild(categoryDiv);
        }
        
        function applySortAndDisplay() {
            displayProducts();
        }
        
        function toggleEditButtons() {
            displayProducts();
        }
        
        function quickEditProduct(productNum) {
            openProductEditorModal(productNum);
        }

        function setProductEditorStatus(message, type) {
            const statusDiv = document.getElementById('productEditorStatus');
            if (!statusDiv) return;

            statusDiv.textContent = message;
            statusDiv.style.display = 'block';
            if (type === 'success') {
                statusDiv.style.background = '#d4edda';
                statusDiv.style.color = '#155724';
            } else if (type === 'error') {
                statusDiv.style.background = '#f8d7da';
                statusDiv.style.color = '#721c24';
            } else {
                statusDiv.style.background = '#fff3cd';
                statusDiv.style.color = '#7a5200';
            }
        }

        function populateSubParentOptions(selectedParentNumber, excludeProductNumber) {
            const select = document.getElementById('editorSubParent');
            if (!select) return;

            const options = ['<option value="">Select parent item...</option>'];
            getSubParentCandidates(excludeProductNumber).forEach(product => {
                const productNumber = String(product['Product Number'] || '');
                const description = product['Product Description'] || productNumber;
                const label = description + ' (' + productNumber + ')';
                const selected = String(selectedParentNumber || '') === productNumber ? ' selected' : '';
                options.push('<option value="' + escapeHtml(productNumber) + '"' + selected + '>' + escapeHtml(label) + '</option>');
            });

            select.innerHTML = options.join('');
        }

        function populateGroupNameOptions(selectedGroupName) {
            const select = document.getElementById('editorGroupName');
            if (!select) return;

            const selectedValue = String(selectedGroupName || 'OTHER').trim() || 'OTHER';
            const optionValues = [];

            currentProducts.forEach(product => {
                const groupName = String(product['Group Name'] || '').trim();
                if (!groupName || String(groupName).toUpperCase() === 'ASSIGNED SUB') {
                    return;
                }
                if (!optionValues.includes(groupName)) {
                    optionValues.push(groupName);
                }
            });

            if (!optionValues.includes('OTHER')) {
                optionValues.push('OTHER');
            }
            if (!optionValues.includes(selectedValue)) {
                optionValues.push(selectedValue);
            }

            optionValues.sort((a, b) => a.localeCompare(b));
            select.innerHTML = optionValues.map(groupName => {
                const selected = groupName === selectedValue ? ' selected' : '';
                return '<option value="' + escapeHtml(groupName) + '"' + selected + '>' + escapeHtml(groupName) + '</option>';
            }).join('');
        }

        function toggleProductEditorClassification() {
            const classification = document.getElementById('editorClassification')?.value || 'categorized';
            const groupInput = document.getElementById('editorGroupName');
            const subParentWrap = document.getElementById('editorSubParentWrap');
            const subParentSelect = document.getElementById('editorSubParent');
            if (!groupInput || !subParentWrap || !subParentSelect) return;

            if (classification === 'sub') {
                if (groupInput.value && groupInput.value !== 'Assigned Sub') {
                    groupInput.dataset.lastNonSubGroup = groupInput.value;
                }
                groupInput.value = 'Assigned Sub';
                groupInput.disabled = true;
                groupInput.style.background = '#f3f4f6';
                subParentWrap.style.display = 'block';
                return;
            }

            if (groupInput.value === 'Assigned Sub') {
                groupInput.value = groupInput.dataset.lastNonSubGroup || 'OTHER';
            }
            groupInput.disabled = false;
            groupInput.style.background = '';
            subParentWrap.style.display = 'none';
            subParentSelect.value = '';
        }

        function openProductEditorModal(productNumber, options = {}) {
            const product = getProductByNumber(productNumber);
            if (!product) {
                alert('Product not found');
                return;
            }

            currentEditingProductNumber = String(product['Product Number'] || '');

            const modal = document.getElementById('productEditorModal');
            const title = document.getElementById('productEditorTitle');
            const subtitle = document.getElementById('productEditorSubtitle');
            const statusDiv = document.getElementById('productEditorStatus');
            const classificationSelect = document.getElementById('editorClassification');
            const groupInput = document.getElementById('editorGroupName');

            document.getElementById('editorProductNumber').value = currentEditingProductNumber;
            document.getElementById('editorDescription').value = product['Product Description'] || '';
            document.getElementById('editorBrand').value = product['Product Brand'] || '';
            document.getElementById('editorPackageSize').value = product['Product Package Size'] || '';
            populateGroupNameOptions(product['Group Name'] || 'OTHER');
            groupInput.value = product['Group Name'] || 'OTHER';
            groupInput.dataset.lastNonSubGroup = isAssignedSubProduct(product) ? 'OTHER' : (product['Group Name'] || 'OTHER');

            populateSubParentOptions(product['Sub Parent Product Number'] || '', currentEditingProductNumber);

            if (options.forceReview) {
                title.textContent = 'Review Unassigned Product';
                subtitle.textContent = 'Classify this Unassigned item as a regular category item or assign it as a sub.';
            } else {
                title.textContent = 'Edit Product';
                subtitle.textContent = 'Update category, details, and sub assignment.';
            }

            if (statusDiv) {
                statusDiv.style.display = 'none';
                statusDiv.textContent = '';
            }

            if (options.classification === 'sub') {
                classificationSelect.value = 'sub';
            } else if (options.classification === 'categorized') {
                classificationSelect.value = 'categorized';
            } else {
                classificationSelect.value = isAssignedSubProduct(product) ? 'sub' : 'categorized';
            }

            toggleProductEditorClassification();
            if (classificationSelect.value === 'sub') {
                document.getElementById('editorSubParent').value = String(product['Sub Parent Product Number'] || '');
            }

            modal.style.display = 'block';
        }

        function closeProductEditorModal() {
            const modal = document.getElementById('productEditorModal');
            const statusDiv = document.getElementById('productEditorStatus');

            currentEditingProductNumber = null;
            if (statusDiv) {
                statusDiv.style.display = 'none';
                statusDiv.textContent = '';
            }
            if (modal) {
                modal.style.display = 'none';
            }
        }

        function saveProductEditorChanges() {
            const productNumber = currentEditingProductNumber || document.getElementById('editorProductNumber')?.value;
            const classification = document.getElementById('editorClassification')?.value || 'categorized';
            const description = document.getElementById('editorDescription')?.value.trim() || '';
            const brand = document.getElementById('editorBrand')?.value.trim() || '';
            const packageSize = document.getElementById('editorPackageSize')?.value.trim() || '';
            const groupNameInput = document.getElementById('editorGroupName');
            const subParentProductNumber = document.getElementById('editorSubParent')?.value || '';

            if (!productNumber) {
                setProductEditorStatus('Missing product number.', 'error');
                return;
            }
            if (!description) {
                setProductEditorStatus('Description is required.', 'error');
                return;
            }
            if (classification === 'sub' && !subParentProductNumber) {
                setProductEditorStatus('Assigned subs must point to a parent product.', 'error');
                return;
            }

            const payload = {
                product_number: productNumber,
                description: description,
                brand: brand,
                package_size: packageSize,
                group_name: classification === 'sub' ? 'Assigned Sub' : (groupNameInput?.value.trim() || 'OTHER'),
                sub_parent_product_number: classification === 'sub' ? subParentProductNumber : ''
            };

            setProductEditorStatus('Saving changes...', 'info');

            fetch('/api/products/update', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(payload)
            })
            .then(response => response.json())
            .then(result => {
                if (!result.success) {
                    setProductEditorStatus(result.message || 'Unable to update product.', 'error');
                    return;
                }

                setUnassignedReviewStatus(result.message, 'success');
                closeProductEditorModal();
                displayProductList();
                loadProducts();
            })
            .catch(error => {
                console.error('Error updating product:', error);
                setProductEditorStatus('Error updating product.', 'error');
            });
        }
        
        function filterProducts() {
            const searchTerm = document.getElementById('searchBox').value.toLowerCase();
            const sections = document.querySelectorAll('.category-section');
            
            sections.forEach(section => {
                const rows = section.querySelectorAll('tbody tr');
                let hasVisibleRows = false;
                
                rows.forEach(row => {
                    const text = row.textContent.toLowerCase();
                    const isVisible = text.includes(searchTerm);
                    row.style.display = isVisible ? '' : 'none';
                    if (isVisible) hasVisibleRows = true;
                });
                
                // Hide entire category if no rows match
                section.style.display = hasVisibleRows ? '' : 'none';
            });
        }
        
        function printInventory() {
            const location = getSelectedLocation();
            const date = document.getElementById('inventoryDate').value || 'Not Set';
            
            // Update print header
            document.getElementById('printLocation').textContent = location;
            document.getElementById('printDate').textContent = date;
            
            // Trigger print dialog
            window.print();
        }

        function saveInventory() {
            const location = getSelectedLocation();
            const date = document.getElementById('inventoryDate').value;
            
            if (!date) {
                showMessage('Please select a date', 'error');
                return;
            }
            
            const inventory = {};
            currentProducts.forEach(product => {
                const qty = document.getElementById('qty_' + product['Product Number']).value;
                if (qty > 0) {
                    inventory[product['Product Number']] = parseInt(qty);
                }
            });
            
            fetch('/api/inventory/save', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({location, date, inventory})
            })
            .then(response => response.json())
            .then(data => {
                showMessage(data.message, 'success');
            })
            .catch(error => {
                showMessage('Error saving inventory', 'error');
            });
        }
        
        function loadInventory() {
            const location = getSelectedLocation();
            const date = document.getElementById('inventoryDate').value;
            
            if (!date) {
                showMessage('Please select a date', 'error');
                return;
            }
            
            fetch('/api/inventory/' + location + '/' + date)
                .then(response => response.json())
                .then(data => {
                    // Reset all quantities
                    currentProducts.forEach(product => {
                        document.getElementById('qty_' + product['Product Number']).value = 0;
                    });
                    
                    // Set loaded quantities
                    for (let productNum in data) {
                        const input = document.getElementById('qty_' + productNum);
                        if (input) {
                            input.value = data[productNum];
                        }
                    }
                    
                    showMessage('Inventory loaded successfully', 'success');
                })
                .catch(error => {
                    showMessage('Error loading inventory', 'error');
                });
        }
        
        function loadInventoriesList() {
            fetch('/api/inventory/list')
                .then(response => response.json())
                .then(data => {
                    allInventories = data;
                    displayInventories(data);
                })
                .catch(error => console.error('Error loading inventories:', error));
        }
        
        function displayInventories(inventories) {
            const container = document.getElementById('inventoriesList');
            container.innerHTML = '';
            
            if (inventories.length === 0) {
                container.innerHTML = '<p style="text-align: center; color: #6c757d; padding: 40px;">No saved inventories found</p>';
                return;
            }
            
            // Group inventories by location
            const byLocation = {};
            inventories.forEach(inv => {
                if (!byLocation[inv.location]) {
                    byLocation[inv.location] = [];
                }
                byLocation[inv.location].push(inv);
            });
            
            // Sort dates within each location (newest first)
            Object.keys(byLocation).forEach(location => {
                byLocation[location].sort((a, b) => new Date(b.date) - new Date(a.date));
            });
            
            // Create sections for each location
            Object.keys(byLocation).sort().forEach(location => {
                const section = document.createElement('div');
                section.className = 'location-section';
                
                // Location header
                const header = document.createElement('div');
                header.className = 'location-header';
                header.innerHTML = '<h3>&#128205; ' + location + '</h3>' +
                    '<span class="location-badge">' + byLocation[location].length + ' inventories</span>';
                header.onclick = () => toggleLocationSection(location);
                
                // Items list
                const itemsList = document.createElement('div');
                itemsList.className = 'inventory-items-list';
                itemsList.id = 'location-' + location.replace(/\\s+/g, '-');
                
                byLocation[location].forEach(inv => {
                    const item = document.createElement('div');
                    item.className = 'inventory-item';
                    item.innerHTML = '<div class="inventory-info">' +
                        '<div class="inventory-date">&#128197; ' + inv.date + '</div>' +
                        '<div class="inventory-meta">' + inv.item_count + ' items</div>' +
                        '</div>' +
                        '<div class="inventory-actions">' +
                        '<button class="btn btn-primary view-inv-btn" onclick="viewInventory(&quot;' + inv.location + '&quot;, &quot;' + inv.date + '&quot;)">&#128065; View</button>' +
                        '<button class="btn btn-success export-inv-btn" onclick="exportInventory(&quot;' + inv.location + '&quot;, &quot;' + inv.date + '&quot;)">&#128229; Export</button>' +
                        '<button class="btn btn-danger delete-inv-btn" onclick="deleteInventoryConfirm(&quot;' + inv.location + '&quot;, &quot;' + inv.date + '&quot;)">&#128465;</button>' +
                        '</div>';
                    itemsList.appendChild(item);
                });
                
                section.appendChild(header);
                section.appendChild(itemsList);
                container.appendChild(section);
            });
        }
        
        function toggleLocationSection(location) {
            const itemsList = document.getElementById('location-' + location.replace(/\\s+/g, '-'));
            itemsList.classList.toggle('expanded');
        }
        
        function toggleAllLocations() {
            const allLists = document.querySelectorAll('.inventory-items-list');
            const anyExpanded = Array.from(allLists).some(list => list.classList.contains('expanded'));
            
            allLists.forEach(list => {
                if (anyExpanded) {
                    list.classList.remove('expanded');
                } else {
                    list.classList.add('expanded');
                }
            });
        }
        
        function deleteInventoryConfirm(location, date) {
            if (!confirm('Delete inventory for ' + location + ' on ' + date + '?')) return;
            deleteInventory(location, date);
        }
        
        function viewInventory(location, date) {
            // Switch to inventory tab and load
            document.querySelector('input[value="' + location + '"]').checked = true;
            document.getElementById('inventoryDate').value = date;
            showTab('inventory');
            loadInventory();
        }
        
        function exportInventory(location, date) {
            window.location.href = '/api/inventory/export/' + location + '/' + date;
        }
        
        function deleteInventory(location, date) {
            if (!confirm('Delete inventory for ' + location + ' on ' + date + '?')) return;
            
            fetch('/api/inventory/delete', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({location, date})
            })
            .then(response => response.json())
            .then(data => {
                if (data.success) {
                    loadInventoriesList();
                    showMessage(data.message, 'success');
                }
            })
            .catch(error => console.error('Error deleting inventory:', error));
        }
        
        function generateSummaryReport() {
            fetch('/api/reports/summary')
                .then(response => response.json())
                .then(data => {
                    let html = '<div style="background: #f8f9fa; padding: 20px; border-radius: 10px;">';
                    html += '<h3>Inventory Summary by Location</h3>';
                    
                    for (let location in data) {
                        html += '<div style="margin: 20px 0; padding: 15px; background: white; border-radius: 8px;">';
                        html += '<h4>' + location + '</h4>';
                        html += '<p><strong>Total Inventories:</strong> ' + data[location].total_inventories + '</p>';
                        html += '<p><strong>Dates:</strong> ' + data[location].dates.join(', ') + '</p>';
                        html += '</div>';
                    }
                    
                    html += '</div>';
                    document.getElementById('reportContent').innerHTML = html;
                })
                .catch(error => console.error('Error generating report:', error));
        }

        function generateEstimateVsActualReport() {
            const location = document.getElementById('estimateLocation').value;
            const reportDate = document.getElementById('estimateReportDate').value;
            const lookbackDays = parseInt(document.getElementById('estimateLookbackDays').value || '56', 10);
            const includeZeroRows = getShowZeroRows('expectedOnHand');
            const statusDiv = document.getElementById('estimateStatus');
            const summaryDiv = document.getElementById('estimateSummary');
            const contentDiv = document.getElementById('estimateContent');
            const transferDiv = document.getElementById('estimateTransferContent');
            const exportBtn = document.getElementById('exportEstimateBtn');

            if (!reportDate) {
                alert('Please choose an inventory date.');
                return;
            }

            statusDiv.style.display = 'block';
            statusDiv.style.background = '#d1ecf1';
            statusDiv.style.color = '#0c5460';
            statusDiv.textContent = 'Loading estimate vs actual report and transfer opportunities...';

            summaryDiv.innerHTML = '';
            contentDiv.innerHTML = '';
            transferDiv.innerHTML = '';
            if (exportBtn) {
                exportBtn.style.display = 'none';
            }

            fetch('/api/reports/estimated-vs-actual', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    location: location,
                    date: reportDate,
                    lookback_days: lookbackDays,
                    include_combined: true,
                    include_zero_rows: includeZeroRows
                })
            })
            .then(response => response.json().then(data => ({ ok: response.ok, data })))
            .then(({ ok, data }) => {
                if (!ok || !data.success) {
                    statusDiv.style.background = '#f8d7da';
                    statusDiv.style.color = '#721c24';
                    statusDiv.textContent = (data && data.message) ? data.message : 'Unable to load report.';
                    if (exportBtn) {
                        exportBtn.style.display = 'none';
                    }
                    return;
                }

                lastEstimateVsActualData = data;
                displayEstimateVsActualReport(data);
                statusDiv.style.background = '#d4edda';
                statusDiv.style.color = '#155724';
                statusDiv.textContent = data.actual_snapshot_available
                    ? 'Expected on-hand report ready. Comparison to actual count included.'
                    : 'Expected on-hand report ready. No actual count exists for that date, so this is estimate-only.';
                if (exportBtn) {
                    exportBtn.style.display = 'inline-block';
                }
            })
            .catch(error => {
                console.error('Estimated vs actual error:', error);
                statusDiv.style.background = '#f8d7da';
                statusDiv.style.color = '#721c24';
                statusDiv.textContent = 'Error loading estimate vs actual report.';
                if (exportBtn) {
                    exportBtn.style.display = 'none';
                }
            });
        }

        function exportEstimateVsActualCSV() {
            if (!lastEstimateVsActualData || !lastEstimateVsActualData.rows) {
                alert('No Estimated vs Actual data to export.');
                return;
            }
            const data = lastEstimateVsActualData;
            const params = new URLSearchParams({
                location: data.location || document.getElementById('estimateLocation').value || 'Kingsville',
                date: data.date || document.getElementById('estimateReportDate').value || '',
                lookback_days: String(data.lookback_days || document.getElementById('estimateLookbackDays').value || 56),
                include_zero_rows: String(getShowZeroRows('expectedOnHand'))
            });
            const url = '/api/reports/estimated-vs-actual/export?' + params.toString();
            const a = document.createElement('a');
            a.href = url;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
        }

        function displayEstimateVsActualReport(data) {
            const summaryDiv = document.getElementById('estimateSummary');
            const contentDiv = document.getElementById('estimateContent');
            const transferDiv = document.getElementById('estimateTransferContent');
            const summary = data.summary || {};
            const rows = data.rows || [];
            const actualAvailable = !!data.actual_snapshot_available;

            let summaryHtml = '<div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-bottom: 14px;">';
            summaryHtml += '<div style="background:#eef5ff; border:2px solid #90caf9; border-radius:10px; padding:12px;">';
            summaryHtml += '<div style="color:#1565c0; font-weight:700; margin-bottom:4px;">Expected On Hand Total</div>';
            summaryHtml += '<div style="font-size:1.6em; font-weight:700;">' + (summary.expected_total || 0) + '</div></div>';

            summaryHtml += '<div style="background:#fff8e1; border:2px solid #ffcc80; border-radius:10px; padding:12px;">';
            summaryHtml += '<div style="color:#ef6c00; font-weight:700; margin-bottom:4px;">Starting Snapshot</div>';
            summaryHtml += '<div style="font-size:1.2em; font-weight:700;">' + escapeHtml(data.starting_snapshot_date || 'N/A') + '</div>';
            summaryHtml += '<div style="font-size:0.95em; margin-top:4px;">Days Since Count: ' + (data.days_since_count || 0) + '</div></div>';

            summaryHtml += '<div style="background:#e8f5e9; border:2px solid #81c784; border-radius:10px; padding:12px;">';
            summaryHtml += '<div style="color:#2e7d32; font-weight:700; margin-bottom:4px;">Receipt Days Since Count</div>';
            summaryHtml += '<div style="font-size:1.6em; font-weight:700;">' + (summary.receipt_days_since_count || 0) + '</div></div>';

            summaryHtml += '<div style="background:#f3e5f5; border:2px solid #ce93d8; border-radius:10px; padding:12px;">';
            summaryHtml += '<div style="color:#6a1b9a; font-weight:700; margin-bottom:4px;">Count Windows Used</div>';
            summaryHtml += '<div style="font-size:1.6em; font-weight:700;">' + (summary.count_windows_used || 0) + '</div></div>';
            summaryHtml += '</div>';

            if (actualAvailable) {
                summaryHtml += '<div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-bottom: 14px;">';
                summaryHtml += '<div style="background:#e8f5e9; border:2px solid #81c784; border-radius:10px; padding:12px;">';
                summaryHtml += '<div style="color:#2e7d32; font-weight:700; margin-bottom:4px;">Actual Total</div>';
                summaryHtml += '<div style="font-size:1.6em; font-weight:700;">' + (summary.actual_total || 0) + '</div></div>';
                summaryHtml += '<div style="background:#fff8e1; border:2px solid #ffcc80; border-radius:10px; padding:12px;">';
                summaryHtml += '<div style="color:#ef6c00; font-weight:700; margin-bottom:4px;">Variance (Actual - Expected)</div>';
                summaryHtml += '<div style="font-size:1.6em; font-weight:700;">' + (summary.variance_total || 0) + '</div></div>';
                summaryHtml += '<div style="background:#f3e5f5; border:2px solid #ce93d8; border-radius:10px; padding:12px;">';
                summaryHtml += '<div style="color:#6a1b9a; font-weight:700; margin-bottom:4px;">Accuracy %</div>';
                summaryHtml += '<div style="font-size:1.6em; font-weight:700;">' + (summary.accuracy_pct || 0) + '%</div></div>';
                summaryHtml += '</div>';
            }

            summaryHtml += '<div style="background:#eef7ff; border:1px solid #bbdefb; border-radius:10px; padding:12px; margin-bottom:14px; color:#0d47a1;">';
            summaryHtml += '<strong>How this estimate works:</strong> start with the last real count on <strong>' + escapeHtml(data.starting_snapshot_date || 'N/A') + '</strong>, add invoice receipts since that count, then subtract estimated depletion based on recent historical usage.';
            if (actualAvailable) {
                summaryHtml += ' Because a real count exists on the selected date, the report also shows variance versus actual.';
            }
            summaryHtml += '</div>';

            summaryHtml += '<p style="margin-bottom:14px; color:#546e7a;">';
            summaryHtml += '<strong>Location:</strong> ' + data.location + ' | ';
            summaryHtml += '<strong>Date:</strong> ' + data.date + ' | ';
            summaryHtml += '<strong>Products Compared:</strong> ' + (summary.products_compared || 0) + ' | ';
            summaryHtml += '<strong>Order Days in Lookback:</strong> ' + (summary.order_days_in_window || 0);
            summaryHtml += '</p>';

            summaryDiv.innerHTML = summaryHtml;

            if (!rows.length) {
                contentDiv.innerHTML = '<div style="background:#fff3cd; color:#856404; padding: 12px; border-radius: 8px;">No expected on-hand rows were produced for this date/location. Make sure you have at least one historical inventory count and some receipt or usage history.</div>';
            } else {
                let tableHtml = '<div class="report-table-shell">';
                tableHtml += '<table class="report-table" style="--report-header-bg:#3949ab; --report-header-color:white;">';
                tableHtml += '<thead><tr>';
                tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:left;">Product #</th>';
                tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:left;">Description</th>';
                tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:left;">Group</th>';
                tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:center;">Start Count</th>';
                tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:center;">Receipts</th>';
                tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:center;">Depletion</th>';
                tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:center;">Expected On Hand</th>';
                if (actualAvailable) {
                    tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:center;">Actual</th>';
                    tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:center;">Variance</th>';
                    tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:center;">Variance %</th>';
                    tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:center;">Status</th>';
                }
                tableHtml += '<th style="padding:9px; border:1px solid #dee2e6; text-align:center;">Usage Source</th>';
                tableHtml += '</tr></thead><tbody>';

                rows.forEach(item => {
                    let varianceBg = '#e8f5e9';
                    if (item.variance != null && (item.variance || 0) < 0) varianceBg = '#ffebee';
                    if (item.variance != null && Math.abs(item.variance || 0) < 0.01) varianceBg = '#f3f4f6';

                    let statusColor = '#2e7d32';
                    if (item.status === 'shortage') statusColor = '#c62828';
                    if (item.status === 'balanced' || item.status === 'estimate-only') statusColor = '#546e7a';

                    const variancePct = item.variance_pct == null ? '-' : (item.variance_pct + '%');
                    const usageSourceLabel = item.usage_source === 'historical_counts'
                        ? 'Count windows'
                        : (item.usage_source === 'order_history_fallback' ? 'Order fallback' : 'No usage history');

                    tableHtml += '<tr>';
                    tableHtml += '<td style="padding:8px; border:1px solid #dee2e6;">' + item.product_number + '</td>';
                    tableHtml += '<td style="padding:8px; border:1px solid #dee2e6;">' + escapeHtml(item.description || '') + '</td>';
                    tableHtml += '<td style="padding:8px; border:1px solid #dee2e6;">' + escapeHtml(item.group || '') + '</td>';
                    tableHtml += '<td style="padding:8px; border:1px solid #dee2e6; text-align:center;">' + (item.starting_inventory || 0) + '</td>';
                    tableHtml += '<td style="padding:8px; border:1px solid #dee2e6; text-align:center;">' + (item.receipts_since_count || 0) + '</td>';
                    tableHtml += '<td style="padding:8px; border:1px solid #dee2e6; text-align:center;">' + (item.estimated_depletion || 0) + '</td>';
                    tableHtml += '<td style="padding:8px; border:1px solid #dee2e6; text-align:center; font-weight:700;">' + (item.expected_on_hand || 0) + '</td>';
                    if (actualAvailable) {
                        tableHtml += '<td style="padding:8px; border:1px solid #dee2e6; text-align:center;">' + (item.actual_qty || 0) + '</td>';
                        tableHtml += '<td style="padding:8px; border:1px solid #dee2e6; text-align:center; background:' + varianceBg + '; font-weight:700;">' + (item.variance || 0) + '</td>';
                        tableHtml += '<td style="padding:8px; border:1px solid #dee2e6; text-align:center;">' + variancePct + '</td>';
                        tableHtml += '<td style="padding:8px; border:1px solid #dee2e6; text-align:center; color:' + statusColor + '; font-weight:700;">' + item.status + '</td>';
                    }
                    tableHtml += '<td style="padding:8px; border:1px solid #dee2e6; text-align:center;">' + usageSourceLabel + '</td>';
                    tableHtml += '</tr>';
                });

                tableHtml += '</tbody></table></div>';
                contentDiv.innerHTML = tableHtml;
            }
            transferDiv.innerHTML = '';
        }
        
        let currentReportData = null;
        let currentWeeklyUsageData = null;
        let currentWeeklyUsageView = 'summary';
        let currentPriceFluctuationData = null;
        let currentPeriodUsageData = null;
        let reportQuickEditHandlersBound = false;

        function escapeAttr(value) {
            return String(value ?? '')
                .replace(/&/g, '&amp;')
                .replace(/"/g, '&quot;')
                .replace(/'/g, '&#39;')
                .replace(/</g, '&lt;')
                .replace(/>/g, '&gt;');
        }

        function formatReportQuickValue(value) {
            const numeric = Number(value);
            if (Number.isNaN(numeric)) {
                return String(value ?? '');
            }
            if (Number.isInteger(numeric)) {
                return String(numeric);
            }
            return String(Math.round(numeric * 100) / 100);
        }

        function buildReportQuickCell(payload, displayValue, options = {}) {
            const encodedPayload = encodeURIComponent(JSON.stringify(payload));
            const inputType = options.inputType || 'number';
            const step = options.step || '0.25';
            const min = options.min || '0';
            const inputValue = options.inputValue ?? displayValue;
            const editorStyle = 'display:none; gap:6px; align-items:center; justify-content:center;';

            if (inputType === 'text') {
                return '<div class="report-quick-edit-cell" data-edit-payload="' + escapeAttr(encodedPayload) + '" style="display:flex; align-items:center; justify-content:center; gap:8px; cursor:pointer;">' +
                    '<span class="report-quick-display" style="font-weight:700;">' + escapeHtml(String(displayValue ?? '')) + '</span>' +
                    '<div class="report-quick-editor" style="' + editorStyle + '">' +
                    '<input type="text" class="report-quick-input" value="' + escapeAttr(String(inputValue ?? '')) + '" style="width:100px; padding:4px 6px; border:1px solid #ced4da; border-radius:4px;" />' +
                    '<button type="button" class="report-quick-save" title="Save" style="padding:4px 8px; border:1px solid #28a745; background:#28a745; color:#fff; border-radius:4px; cursor:pointer;">&#128190;</button>' +
                    '<button type="button" class="report-quick-cancel" title="Cancel" style="padding:4px 8px; border:1px solid #6c757d; background:#6c757d; color:#fff; border-radius:4px; cursor:pointer;">x</button>' +
                    '</div>' +
                    '</div>';
            }

            return '<div class="report-quick-edit-cell" data-edit-payload="' + escapeAttr(encodedPayload) + '" style="display:flex; align-items:center; justify-content:center; gap:8px; cursor:pointer;">' +
                '<span class="report-quick-display" style="font-weight:700;">' + escapeHtml(String(displayValue ?? '')) + '</span>' +
                '<div class="report-quick-editor" style="' + editorStyle + '">' +
                '<input type="number" class="report-quick-input" min="' + min + '" step="' + step + '" value="' + escapeAttr(String(inputValue ?? 0)) + '" style="width:84px; padding:4px 6px; border:1px solid #ced4da; border-radius:4px;" />' +
                '<button type="button" class="report-quick-save" title="Save" style="padding:4px 8px; border:1px solid #28a745; background:#28a745; color:#fff; border-radius:4px; cursor:pointer;">&#128190;</button>' +
                '<button type="button" class="report-quick-cancel" title="Cancel" style="padding:4px 8px; border:1px solid #6c757d; background:#6c757d; color:#fff; border-radius:4px; cursor:pointer;">x</button>' +
                '</div>' +
                '</div>';
        }

        function closeAllReportQuickEditors(exceptCell = null) {
            const container = document.getElementById('reportContent');
            if (!container) {
                return;
            }

            container.querySelectorAll('.report-quick-edit-cell').forEach(cell => {
                if (exceptCell && cell === exceptCell) {
                    return;
                }
                const display = cell.querySelector('.report-quick-display');
                const editor = cell.querySelector('.report-quick-editor');
                if (display && editor) {
                    display.style.display = '';
                    editor.style.display = 'none';
                }
            });
        }

        function openReportQuickEditor(cell) {
            closeAllReportQuickEditors(cell);
            const display = cell.querySelector('.report-quick-display');
            const editor = cell.querySelector('.report-quick-editor');
            const input = cell.querySelector('.report-quick-input');
            if (!display || !editor || !input) {
                return;
            }
            display.style.display = 'none';
            editor.style.display = 'flex';
            input.focus();
            input.select();
        }

        function saveReportQuickEdit(cell) {
            const payloadRaw = cell.getAttribute('data-edit-payload');
            if (!payloadRaw) {
                return;
            }

            let payload;
            try {
                payload = JSON.parse(decodeURIComponent(payloadRaw));
            } catch (e) {
                showMessage('Could not read edit data for this cell.', 'error');
                return;
            }

            const input = cell.querySelector('.report-quick-input');
            if (!input) {
                return;
            }

            const saveBtn = cell.querySelector('.report-quick-save');
            const originalSaveText = saveBtn ? saveBtn.innerHTML : '';
            if (saveBtn) {
                saveBtn.disabled = true;
                saveBtn.innerHTML = '...';
            }

            if (payload.edit_type === 'package_size') {
                const packageSize = String(input.value || '').trim();
                if (!packageSize) {
                    showMessage('Package size cannot be empty.', 'error');
                    if (saveBtn) {
                        saveBtn.disabled = false;
                        saveBtn.innerHTML = originalSaveText;
                    }
                    return;
                }

                fetch('/api/products/update-package-size', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({
                        product_number: payload.product_number,
                        package_size: packageSize
                    })
                })
                    .then(response => response.json())
                    .then(result => {
                        if (!result.success) {
                            throw new Error(result.message || 'Failed to update package size');
                        }
                        showMessage('Package size updated.', 'success');
                        generateProductActivityReport();
                    })
                    .catch(error => {
                        showMessage(error.message || 'Failed to update package size', 'error');
                    })
                    .finally(() => {
                        if (saveBtn) {
                            saveBtn.disabled = false;
                            saveBtn.innerHTML = originalSaveText;
                        }
                    });

                return;
            }

            const qty = Number(input.value);
            if (Number.isNaN(qty) || qty < 0) {
                showMessage('Quantity must be zero or greater.', 'error');
                if (saveBtn) {
                    saveBtn.disabled = false;
                    saveBtn.innerHTML = originalSaveText;
                }
                return;
            }

            fetch('/api/reports/product-activity/update-cell', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    product_number: payload.product_number,
                    location: payload.location,
                    date: payload.date,
                    source_type: payload.source_type,
                    quantity: qty
                })
            })
                .then(response => response.json())
                .then(result => {
                    if (!result.success) {
                        throw new Error(result.message || 'Failed to save quick edit');
                    }
                    showMessage('Cell updated.', 'success');
                    generateProductActivityReport();
                })
                .catch(error => {
                    showMessage(error.message || 'Failed to save quick edit', 'error');
                })
                .finally(() => {
                    if (saveBtn) {
                        saveBtn.disabled = false;
                        saveBtn.innerHTML = originalSaveText;
                    }
                });
        }

        function initializeReportQuickEditHandlers() {
            if (reportQuickEditHandlersBound) {
                return;
            }

            const reportContent = document.getElementById('reportContent');
            if (!reportContent) {
                return;
            }

            reportContent.addEventListener('click', function(event) {
                const saveBtn = event.target.closest('.report-quick-save');
                if (saveBtn) {
                    event.preventDefault();
                    event.stopPropagation();
                    const cell = saveBtn.closest('.report-quick-edit-cell');
                    if (cell) {
                        saveReportQuickEdit(cell);
                    }
                    return;
                }

                const cancelBtn = event.target.closest('.report-quick-cancel');
                if (cancelBtn) {
                    event.preventDefault();
                    event.stopPropagation();
                    closeAllReportQuickEditors();
                    return;
                }

                const cell = event.target.closest('.report-quick-edit-cell');
                if (cell) {
                    openReportQuickEditor(cell);
                    return;
                }

                closeAllReportQuickEditors();
            });

            reportContent.addEventListener('keydown', function(event) {
                if (event.key === 'Escape') {
                    closeAllReportQuickEditors();
                    return;
                }

                if (event.key === 'Enter') {
                    const input = event.target.closest('.report-quick-input');
                    if (input) {
                        event.preventDefault();
                        const cell = input.closest('.report-quick-edit-cell');
                        if (cell) {
                            saveReportQuickEdit(cell);
                        }
                    }
                }
            });

            reportQuickEditHandlersBound = true;
        }
        
        function generateProductActivityReport() {
            ensureReportCardOpen('productActivityBody', 'productActivityChevron');
            const location = document.getElementById('reportLocation').value;
            const startDate = document.getElementById('reportStartDate').value;
            const endDate = document.getElementById('reportEndDate').value;
            const includeZeroRows = getShowZeroRows('productActivity');
            const reportContent = document.getElementById('reportContent');
            
            if (!startDate || !endDate) {
                reportContent.innerHTML = '<div style="background: #fff3cd; color: #856404; padding: 12px; border-radius: 8px; margin-top: 10px;">Please select both start and end dates.</div>';
                return;
            }
            
            if (startDate > endDate) {
                reportContent.innerHTML = '<div style="background: #f8d7da; color: #721c24; padding: 12px; border-radius: 8px; margin-top: 10px;">Start date must be before end date.</div>';
                return;
            }

            reportContent.innerHTML = '<div style="background: #e3f2fd; color: #0d47a1; padding: 12px; border-radius: 8px; margin-top: 10px;">Generating report...</div>';
            
            fetch(`/api/reports/product-activity?location=${encodeURIComponent(location)}&start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(endDate)}&include_zero_rows=${includeZeroRows}`)
                .then(response => {
                    if (!response.ok) {
                        throw new Error('Request failed with status ' + response.status);
                    }
                    return response.json();
                })
                .then(data => {
                    if (!data.success) {
                        reportContent.innerHTML = '<div style="background: #f8d7da; color: #721c24; padding: 12px; border-radius: 8px; margin-top: 10px;">Error: ' + (data.message || 'Failed to generate report') + '</div>';
                        return;
                    }
                    
                    currentReportData = data;
                    displayProductActivityReport(data);
                    document.getElementById('exportReportBtn').style.display = 'inline-block';
                })
                .catch(error => {
                    console.error('Error generating report:', error);
                    reportContent.innerHTML = '<div style="background: #f8d7da; color: #721c24; padding: 12px; border-radius: 8px; margin-top: 10px;">Error generating report. Check console/network and try again.</div>';
                });
        }
        
        function displayProductActivityReport(data) {
            initializeReportQuickEditHandlers();
            let html = '<div style="background: #f8f9fa; padding: 20px; border-radius: 10px;">';
            html += '<h3>Product Activity Report</h3>';
            html += '<p><strong>Date Range:</strong> ' + data.date_range.start + ' to ' + data.date_range.end + '</p>';
            html += '<p><strong>Location:</strong> ' + (data.location === 'all' ? 'All Locations' : data.location) + '</p>';
            html += '<p><strong>Total Products:</strong> ' + data.total_products + '</p>';
            html += '<p style="margin:8px 0 0 0; color:#495057;"><small>Quick edit: click a value, adjust, then save &#128190;.</small></p>';
            
            // Legend for colors
            html += '<div style="display: flex; gap: 20px; margin-top: 15px; padding: 10px; background: white; border-radius: 5px;">';
            html += '<div><span style="display: inline-block; width: 20px; height: 20px; background: #e3f2fd; border: 1px solid #90caf9; vertical-align: middle;"></span> <strong>Inventory Count</strong></div>';
            html += '<div><span style="display: inline-block; width: 20px; height: 20px; background: #fff3e0; border: 1px solid #ffb74d; vertical-align: middle;"></span> <strong>Order/Delivery</strong></div>';
            html += '</div>';
            
            if (data.products.length === 0) {
                html += '<p style="color: #6c757d; margin-top: 20px;">No activity found for the selected date range.</p>';
            } else {
                // Keep products in CSV order (no sorting)
                
                // Collect all unique dates and locations from both inventory and orders
                let allDates = new Map(); // Map of date -> {location -> type (inventory/order)}
                
                data.products.forEach(product => {
                    if (product.inventory_dates) {
                        product.inventory_dates.forEach(inv => {
                            if (!allDates.has(inv.date)) {
                                allDates.set(inv.date, new Map());
                            }
                            if (!allDates.get(inv.date).has(inv.location)) {
                                allDates.get(inv.date).set(inv.location, new Set());
                            }
                            allDates.get(inv.date).get(inv.location).add('inventory');
                        });
                    }
                    if (product.order_dates) {
                        product.order_dates.forEach(ord => {
                            if (!allDates.has(ord.date)) {
                                allDates.set(ord.date, new Map());
                            }
                            if (!allDates.get(ord.date).has(ord.location)) {
                                allDates.get(ord.date).set(ord.location, new Set());
                            }
                            allDates.get(ord.date).get(ord.location).add('order');
                        });
                    }
                });
                
                // Sort dates
                let sortedDates = Array.from(allDates.keys()).sort();
                const productNumberWidth = 90;
                const descriptionWidth = 220;
                const brandWidth = 140;
                const packageWidth = 100;
                const summaryColumnWidth = 82;
                const dynamicColumnWidth = 92;
                const stickyHeaderStyle = 'z-index: 14; padding: 8px 6px; text-align: center; border: 1px solid #dee2e6; font-size: 11px; line-height: 1.2; white-space: nowrap;';
                const stickyLeftCol0 = 'left: 0; background: #ffffff;';
                const stickyLeftCol1 = 'left: ' + productNumberWidth + 'px; background: #ffffff;';
                const stickyLeftCol2 = 'left: ' + (productNumberWidth + descriptionWidth) + 'px; background: #ffffff;';
                const stickyLeftCol3 = 'left: ' + (productNumberWidth + descriptionWidth + brandWidth) + 'px; background: #f7f7ff;';
                const stickyHeaderCol0 = 'left: 0; background: #6f42c1; color: white;';
                const stickyHeaderCol1 = 'left: ' + productNumberWidth + 'px; background: #6f42c1; color: white;';
                const stickyHeaderCol2 = 'left: ' + (productNumberWidth + descriptionWidth) + 'px; background: #6f42c1; color: white;';
                const stickyHeaderCol3 = 'left: ' + (productNumberWidth + descriptionWidth + brandWidth) + 'px; background: #6f42c1; color: white;';
                const baseCellStyle = 'padding: 6px; border: 1px solid #dee2e6; vertical-align: top;';
                const fixedCellStyle = baseCellStyle + ' white-space: nowrap; overflow: hidden; text-overflow: ellipsis;';

                function getCompactLocationLabel(location) {
                    const normalizedLocation = String(location || '').trim().toLowerCase();
                    if (normalizedLocation === 'kingsville') {
                        return 'King';
                    }
                    if (normalizedLocation === 'alice') {
                        return 'Alice';
                    }
                    return String(location || '').trim();
                }

                function getCompactEventLabel(types) {
                    const hasInventory = types.has('inventory');
                    const hasOrder = types.has('order');
                    if (hasInventory && hasOrder) {
                        return { short: 'INV+O', full: 'Inventory + Order' };
                    }
                    if (hasOrder) {
                        return { short: 'O', full: 'Order' };
                    }
                    return { short: 'INV', full: 'Inventory' };
                }

                const dynamicColumnCount = sortedDates.reduce((total, date) => total + allDates.get(date).size, 0);
                const tableMinWidth = (productNumberWidth + descriptionWidth + brandWidth + packageWidth) + (5 * summaryColumnWidth) + (dynamicColumnCount * dynamicColumnWidth);

                html += '<div class="product-activity-report-shell">';
                html += '<table class="product-activity-report-table" style="min-width: ' + tableMinWidth + 'px;">';
                html += '<thead><tr style="background: #6f42c1; color: white;">';
                html += '<th class="sticky-col" style="' + stickyHeaderCol0 + ' width: ' + productNumberWidth + 'px; min-width: ' + productNumberWidth + 'px; max-width: ' + productNumberWidth + 'px; padding: 8px 6px; text-align: left; border: 1px solid #dee2e6;">Prod #</th>';
                html += '<th class="sticky-col" style="' + stickyHeaderCol1 + ' width: ' + descriptionWidth + 'px; min-width: ' + descriptionWidth + 'px; max-width: ' + descriptionWidth + 'px; padding: 8px 6px; text-align: left; border: 1px solid #dee2e6;" title="Description">Desc</th>';
                html += '<th class="sticky-col" style="' + stickyHeaderCol2 + ' width: ' + brandWidth + 'px; min-width: ' + brandWidth + 'px; max-width: ' + brandWidth + 'px; padding: 8px 6px; text-align: left; border: 1px solid #dee2e6;">Brand</th>';
                html += '<th class="sticky-col" style="' + stickyHeaderCol3 + ' width: ' + packageWidth + 'px; min-width: ' + packageWidth + 'px; max-width: ' + packageWidth + 'px; padding: 8px 6px; text-align: left; border: 1px solid #dee2e6;" title="Package Size">Pkg</th>';
                html += '<th class="summary-cell" style="' + stickyHeaderStyle + ' background: #28a745;" title="Beginning Inventory">Begin INV</th>';
                html += '<th class="summary-cell" style="' + stickyHeaderStyle + ' background: #ffc107;" title="Total Orders">ORD</th>';
                html += '<th class="summary-cell" style="' + stickyHeaderStyle + ' background: #dc3545;" title="Ending Inventory">End INV</th>';
                html += '<th class="summary-cell" style="' + stickyHeaderStyle + ' background: #007bff; font-weight: bold;" title="Usage = Beginning Inventory + Orders - Ending Inventory">Usage</th>';
                html += '<th class="summary-cell" style="' + stickyHeaderStyle + ' background: #6f42c1; color: white; font-weight: bold;" title="Cases Required (Usage ÷ Package Size)">Cases</th>';
                
                // Add column for each date/location combo
                sortedDates.forEach(date => {
                    let locationTypes = allDates.get(date);
                    let locations = Array.from(locationTypes.keys()).sort();
                    locations.forEach(loc => {
                        let types = locationTypes.get(loc);
                        let compactLabel = getCompactEventLabel(types);
                        let compactLocation = getCompactLocationLabel(loc);
                        html += '<th class="dynamic-header" style="' + stickyHeaderStyle + ' width: ' + dynamicColumnWidth + 'px; min-width: ' + dynamicColumnWidth + 'px; max-width: ' + dynamicColumnWidth + 'px; background: #8e70c7;" title="' + date + ' (' + escapeHtml(loc) + ') - ' + compactLabel.full + '">' + date + '<br>(' + escapeHtml(compactLocation) + ')<br><small>' + compactLabel.short + '</small></th>';
                    });
                });
                
                html += '</tr></thead><tbody>';
                
                data.products.forEach(product => {
                    const isRolledRow = Number(product.rolled_up_sub_count || 0) > 0;
                    const productDescription = escapeHtml(product.description || '');
                    const productBrand = escapeHtml(product.brand || '');
                    const productPackageSize = escapeHtml(product.package_size || '');
                    html += '<tr style="border-bottom: 1px solid #dee2e6;">';
                    html += '<td class="sticky-col" style="' + stickyLeftCol0 + ' width: ' + productNumberWidth + 'px; min-width: ' + productNumberWidth + 'px; max-width: ' + productNumberWidth + 'px; ' + fixedCellStyle + '">' + product.product_number;
                    // Add Case Count badge if applicable
                    if (product.case_count_type && product.case_count_type.toUpperCase() === 'YES') {
                        html += '<br><span style="background: #ffc107; color: #000; padding: 2px 6px; border-radius: 3px; font-size: 0.75em; font-weight: bold;">CASE COUNT</span>';
                    }
                    if (isRolledRow) {
                        html += '<br><span style="background:#d1ecf1; color:#0c5460; padding:2px 6px; border-radius:3px; font-size:0.75em; font-weight:bold;">ROLLUP +' + Number(product.rolled_up_sub_count || 0) + '</span>';
                    }
                    html += '</td>';
                    html += '<td class="sticky-col" style="' + stickyLeftCol1 + ' width: ' + descriptionWidth + 'px; min-width: ' + descriptionWidth + 'px; max-width: ' + descriptionWidth + 'px; ' + fixedCellStyle + '" title="' + productDescription + '">' + productDescription;
                    if (isRolledRow) {
                        html += '<br><small style="color:#0c5460;">Includes assigned sub items</small>';
                    }
                    html += '</td>';
                    html += '<td class="sticky-col" style="' + stickyLeftCol2 + ' width: ' + brandWidth + 'px; min-width: ' + brandWidth + 'px; max-width: ' + brandWidth + 'px; ' + fixedCellStyle + '" title="' + productBrand + '">' + productBrand + '</td>';

                    html += '<td class="sticky-col" style="' + stickyLeftCol3 + ' width: ' + packageWidth + 'px; min-width: ' + packageWidth + 'px; max-width: ' + packageWidth + 'px; ' + fixedCellStyle + ' text-align:center;" title="' + productPackageSize + '">';
                    if (isRolledRow) {
                        html += productPackageSize;
                    } else {
                        html += buildReportQuickCell(
                            {
                                edit_type: 'package_size',
                                product_number: product.product_number
                            },
                            product.package_size || '',
                            {
                                inputType: 'text',
                                inputValue: product.package_size || ''
                            }
                        );
                    }
                    html += '</td>';
                    
                    // Add usage calculation columns
                    html += '<td class="summary-cell" style="' + baseCellStyle + ' text-align: center; background: #d4edda; font-weight: bold; min-width: ' + summaryColumnWidth + 'px;">';
                    if (product.beginning_inventory_meta) {
                        html += buildReportQuickCell(
                            {
                                edit_type: 'quantity',
                                source_type: 'inventory',
                                product_number: product.product_number,
                                location: product.beginning_inventory_meta.location,
                                date: product.beginning_inventory_meta.date
                            },
                            formatReportQuickValue(product.beginning_inventory || 0),
                            {
                                inputValue: product.beginning_inventory || 0,
                                step: '0.25',
                                min: '0'
                            }
                        );
                    } else {
                        html += formatReportQuickValue(product.beginning_inventory || 0);
                    }
                    html += '</td>';

                    html += '<td class="summary-cell" style="' + baseCellStyle + ' text-align: center; background: #fff3cd; font-weight: bold; min-width: ' + summaryColumnWidth + 'px;">';
                    if (product.total_orders_meta) {
                        html += buildReportQuickCell(
                            {
                                edit_type: 'quantity',
                                source_type: 'order',
                                product_number: product.product_number,
                                location: product.total_orders_meta.location,
                                date: product.total_orders_meta.date
                            },
                            formatReportQuickValue(product.total_orders || 0),
                            {
                                inputValue: product.total_orders || 0,
                                step: '0.25',
                                min: '0'
                            }
                        );
                    } else {
                        html += formatReportQuickValue(product.total_orders || 0);
                    }
                    html += '</td>';

                    html += '<td class="summary-cell" style="' + baseCellStyle + ' text-align: center; background: #f8d7da; font-weight: bold; min-width: ' + summaryColumnWidth + 'px;">';
                    if (product.ending_inventory_meta) {
                        html += buildReportQuickCell(
                            {
                                edit_type: 'quantity',
                                source_type: 'inventory',
                                product_number: product.product_number,
                                location: product.ending_inventory_meta.location,
                                date: product.ending_inventory_meta.date
                            },
                            formatReportQuickValue(product.ending_inventory || 0),
                            {
                                inputValue: product.ending_inventory || 0,
                                step: '0.25',
                                min: '0'
                            }
                        );
                    } else {
                        html += formatReportQuickValue(product.ending_inventory || 0);
                    }
                    html += '</td>';
                    html += '<td class="summary-cell" style="' + baseCellStyle + ' text-align: center; background: #cce5ff; font-weight: bold; min-width: ' + summaryColumnWidth + 'px;">' + 
                        formatReportQuickValue(product.usage || 0) + '</td>';
                    html += '<td class="summary-cell" style="' + baseCellStyle + ' text-align: center; background: #e9d5ff; font-weight: bold; min-width: ' + summaryColumnWidth + 'px;">' + 
                        formatReportQuickValue(product.cases_required || 0) + '</td>';
                    
                    // Create maps for inventory and orders
                    let productInventory = new Map();
                    let productOrders = new Map();
                    
                    if (product.inventory_dates) {
                        product.inventory_dates.forEach(inv => {
                            let key = inv.date + '|' + inv.location;
                            productInventory.set(key, inv.quantity);
                        });
                    }
                    
                    if (product.order_dates) {
                        product.order_dates.forEach(ord => {
                            let key = ord.date + '|' + ord.location;
                            productOrders.set(key, ord.quantity);
                        });
                    }
                    
                    // Fill in quantities for each date/location
                    sortedDates.forEach(date => {
                        let locationTypes = allDates.get(date);
                        let locations = Array.from(locationTypes.keys()).sort();
                        locations.forEach(loc => {
                            let key = date + '|' + loc;
                            let types = locationTypes.get(loc);
                            
                            let invQty = productInventory.get(key);
                            let ordQty = productOrders.get(key);
                            
                            // Determine background color based on what data we have
                            let bgColor = '#fff';
                            let displayValue = '0';
                            
                            if (types.has('inventory') && types.has('order')) {
                                // Both inventory and order on same date
                                bgColor = '#f0e5ff'; // Light purple blend
                                displayValue = '<div style="display:flex; flex-direction:column; gap:6px;">';
                                if (isRolledRow) {
                                    displayValue += '<div><small style="color:#495057;">INV</small> ' + formatReportQuickValue(invQty || 0) + '</div>';
                                    displayValue += '<div><small style="color:#ff6f00;">ORD</small> ' + formatReportQuickValue(ordQty || 0) + '</div>';
                                } else {
                                    displayValue += '<div><small style="color:#495057;">INV</small> ' + buildReportQuickCell(
                                        {
                                            edit_type: 'quantity',
                                            source_type: 'inventory',
                                            product_number: product.product_number,
                                            location: loc,
                                            date: date
                                        },
                                        formatReportQuickValue(invQty || 0),
                                        {
                                            inputValue: invQty || 0,
                                            step: '0.25',
                                            min: '0'
                                        }
                                    ) + '</div>';
                                    displayValue += '<div><small style="color:#ff6f00;">ORD</small> ' + buildReportQuickCell(
                                        {
                                            edit_type: 'quantity',
                                            source_type: 'order',
                                            product_number: product.product_number,
                                            location: loc,
                                            date: date
                                        },
                                        formatReportQuickValue(ordQty || 0),
                                        {
                                            inputValue: ordQty || 0,
                                            step: '0.25',
                                            min: '0'
                                        }
                                    ) + '</div>';
                                }
                                displayValue += '</div>';
                            } else if (types.has('order')) {
                                // Order only
                                bgColor = '#fff3e0'; // Light orange
                                displayValue = isRolledRow
                                    ? formatReportQuickValue(ordQty || 0)
                                    : buildReportQuickCell(
                                        {
                                            edit_type: 'quantity',
                                            source_type: 'order',
                                            product_number: product.product_number,
                                            location: loc,
                                            date: date
                                        },
                                        formatReportQuickValue(ordQty || 0),
                                        {
                                            inputValue: ordQty || 0,
                                            step: '0.25',
                                            min: '0'
                                        }
                                    );
                            } else {
                                // Inventory only
                                bgColor = '#e3f2fd'; // Light blue
                                displayValue = isRolledRow
                                    ? formatReportQuickValue(invQty || 0)
                                    : buildReportQuickCell(
                                        {
                                            edit_type: 'quantity',
                                            source_type: 'inventory',
                                            product_number: product.product_number,
                                            location: loc,
                                            date: date
                                        },
                                        formatReportQuickValue(invQty || 0),
                                        {
                                            inputValue: invQty || 0,
                                            step: '0.25',
                                            min: '0'
                                        }
                                    );
                            }
                            
                            html += '<td class="dynamic-cell" style="' + baseCellStyle + ' text-align: center; background: ' + bgColor + '; min-width: ' + dynamicColumnWidth + 'px; width: ' + dynamicColumnWidth + 'px; max-width: ' + dynamicColumnWidth + 'px;">';
                            html += displayValue;
                            html += '</td>';
                        });
                    });
                    
                    html += '</tr>';
                });
                
                html += '</tbody></table></div>';
            }
            
            html += '</div>';
            document.getElementById('reportContent').innerHTML = html;
        }

        function generateWeeklyUsageReport() {
            ensureReportCardOpen('weeklyUsageBody', 'weeklyUsageChevron');
            const location = document.getElementById('weeklyUsageLocation').value;
            const startDate = document.getElementById('weeklyUsageStartDate').value;
            const endDate = document.getElementById('weeklyUsageEndDate').value;
            const includeZeroRows = getShowZeroRows('weeklyUsage');
            const container = document.getElementById('weeklyUsageContent');

            if (!startDate || !endDate) {
                container.innerHTML = '<div style="background: #fff3cd; color: #856404; padding: 12px; border-radius: 8px; margin-top: 10px;">Please select both start and end dates.</div>';
                return;
            }

            if (startDate > endDate) {
                container.innerHTML = '<div style="background: #f8d7da; color: #721c24; padding: 12px; border-radius: 8px; margin-top: 10px;">Start date must be before end date.</div>';
                return;
            }

            container.innerHTML = '<div style="background: #e3f2fd; color: #0d47a1; padding: 12px; border-radius: 8px; margin-top: 10px;">Generating weekly usage report...</div>';
            document.getElementById('exportWeeklyUsageBtn').style.display = 'none';

            fetch(`/api/reports/weekly-usage?location=${encodeURIComponent(location)}&start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(endDate)}&include_zero_rows=${includeZeroRows}`)
                .then(response => {
                    if (!response.ok) {
                        throw new Error('Request failed with status ' + response.status);
                    }
                    return response.json();
                })
                .then(data => {
                    if (!data.success) {
                        container.innerHTML = '<div style="background: #f8d7da; color: #721c24; padding: 12px; border-radius: 8px; margin-top: 10px;">Error: ' + (data.message || 'Failed to generate weekly usage report') + '</div>';
                        return;
                    }

                    currentWeeklyUsageData = data;
                    currentWeeklyUsageView = 'summary';
                    displayWeeklyUsageReport(data);
                    document.getElementById('exportWeeklyUsageBtn').style.display = 'inline-block';
                })
                .catch(error => {
                    console.error('Error generating weekly usage report:', error);
                    container.innerHTML = '<div style="background: #f8d7da; color: #721c24; padding: 12px; border-radius: 8px; margin-top: 10px;">Error generating weekly usage report. Check console/network and try again.</div>';
                });
        }

        function displayWeeklyUsageReport(data) {
            const container = document.getElementById('weeklyUsageContent');
            const rows = data.rows || [];
            const used = data.windows_used || [];
            const skipped = data.windows_skipped || [];
            const isRawView = currentWeeklyUsageView === 'raw';

            const formatWeeklyUsageNumber = (value, decimals = 2) => {
                const numericValue = Number(value || 0);
                if (!Number.isFinite(numericValue)) {
                    return '0';
                }
                return numericValue.toLocaleString(undefined, {
                    minimumFractionDigits: 0,
                    maximumFractionDigits: decimals
                });
            };

            const summarizedRows = [];
            const rowsByProduct = new Map();

            rows.forEach(item => {
                const productNumber = String(item.product_number || '');
                if (!rowsByProduct.has(productNumber)) {
                    const summary = {
                        product_number: productNumber,
                        description: item.description || '',
                        group: item.group || '',
                        first_window_start: item.window_start || '',
                        last_window_end: item.window_end || '',
                        beginning_inventory: Number(item.beginning_inventory || 0),
                        total_orders: 0,
                        ending_inventory: Number(item.ending_inventory || 0),
                        total_usage: 0,
                        avg_8day_usage_4w: Number(item.avg_8day_usage_4w || item.avg_weekly_usage_4w || 0),
                        avg_daily_usage_4w: Number(item.avg_daily_usage_4w || 0),
                        windows_count: 0
                    };
                    rowsByProduct.set(productNumber, summary);
                    summarizedRows.push(summary);
                }

                const summary = rowsByProduct.get(productNumber);
                summary.windows_count += 1;
                summary.total_orders += Number(item.total_orders || 0);
                summary.total_usage += Number(item.usage || 0);
                summary.ending_inventory = Number(item.ending_inventory || 0);
                summary.last_window_end = item.window_end || summary.last_window_end;
                summary.avg_8day_usage_4w = Number(item.avg_8day_usage_4w || item.avg_weekly_usage_4w || 0);
                summary.avg_daily_usage_4w = Number(item.avg_daily_usage_4w || 0);
            });

            let html = '<div style="background: #f8f9fa; padding: 20px; border-radius: 10px; margin-top: 10px;">';
            html += '<h3>Weekly Usage</h3>';
            html += '<p><strong>Location:</strong> ' + (data.location || '') + '</p>';
            html += '<p><strong>Date Range:</strong> ' + (data.start_date || '') + ' to ' + (data.end_date || '') + '</p>';
            html += '<p><strong>Windows Used:</strong> ' + used.length + ' | <strong>Windows Skipped:</strong> ' + skipped.length + ' | <strong>' + (isRawView ? 'Rows' : 'Products Shown') + ':</strong> ' + (isRawView ? rows.length : summarizedRows.length) + '</p>';
            html += '<div style="display:flex; gap:8px; flex-wrap:wrap; margin:12px 0 6px 0;">';
            html += '<button class="btn" onclick="setWeeklyUsageView(\\'summary\\')" style="background:' + (isRawView ? '#e9ecef' : '#1e88e5') + '; color:' + (isRawView ? '#495057' : 'white') + ';">Summary by Product</button>';
            html += '<button class="btn" onclick="setWeeklyUsageView(\\'raw\\')" style="background:' + (isRawView ? '#1e88e5' : '#e9ecef') + '; color:' + (isRawView ? 'white' : '#495057') + ';">Raw Per-Window Rows</button>';
            html += '</div>';
            if (!isRawView && used.length > 1) {
                html += '<p style="color:#6c757d; margin-top: 6px;">Each product is now summarized across the selected weekly windows instead of repeating once per window.</p>';
            } else if (isRawView && used.length > 1) {
                html += '<p style="color:#6c757d; margin-top: 6px;">Raw view shows one row per product for each valid weekly window.</p>';
            }

            if (skipped.length > 0) {
                html += '<div style="background:#fff3cd; color:#856404; padding:10px; border-radius:8px; margin:10px 0;">';
                html += '<strong>Skipped windows:</strong> ' + skipped.map(w => (w.window_start + ' to ' + w.window_end)).join('; ');
                html += '</div>';
            }

            if ((isRawView ? rows.length : summarizedRows.length) === 0) {
                html += '<p style="color:#6c757d;">No rows available for this range/location. Make sure both weekly boundary snapshots exist.</p>';
                html += '</div>';
                container.innerHTML = html;
                return;
            }

            html += '<div class="report-table-shell" style="margin-top:14px;">';
            html += '<table class="report-table" style="--report-header-bg:#1e88e5; --report-header-color:white;">';
            html += '<thead><tr>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">Product #</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">Description</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">Group</th>';
            if (isRawView) {
                html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">Week Start</th>';
                html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">Week End</th>';
            } else {
                html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">Windows</th>';
                html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">Range Start</th>';
                html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">Range End</th>';
            }
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">Begin</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">Orders In</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">End</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">' + (isRawView ? 'Usage (8d)' : 'Total Usage') + '</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">Avg 8-Day (Latest 4w)</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">Avg Daily (Latest 4w)</th>';
            html += '</tr></thead><tbody>';

            if (isRawView) {
                rows.forEach(item => {
                    html += '<tr>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + (item.product_number || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + escapeHtml(item.description || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + escapeHtml(item.group || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + (item.window_start || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + (item.window_end || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">' + formatWeeklyUsageNumber(item.beginning_inventory) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">' + formatWeeklyUsageNumber(item.total_orders) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">' + formatWeeklyUsageNumber(item.ending_inventory) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right; font-weight: 600;">' + formatWeeklyUsageNumber(item.usage) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right; font-weight: 600; background:#eef7ff;">' + formatWeeklyUsageNumber(item.avg_8day_usage_4w || item.avg_weekly_usage_4w) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">' + formatWeeklyUsageNumber(item.avg_daily_usage_4w, 4) + '</td>';
                    html += '</tr>';
                });
            } else {
                summarizedRows.forEach(item => {
                    html += '<tr>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + (item.product_number || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + escapeHtml(item.description || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + escapeHtml(item.group || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">' + item.windows_count + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + (item.first_window_start || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + (item.last_window_end || '') + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">' + formatWeeklyUsageNumber(item.beginning_inventory) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">' + formatWeeklyUsageNumber(item.total_orders) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">' + formatWeeklyUsageNumber(item.ending_inventory) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right; font-weight: 600;">' + formatWeeklyUsageNumber(item.total_usage) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right; font-weight: 600; background:#eef7ff;">' + formatWeeklyUsageNumber(item.avg_8day_usage_4w) + '</td>';
                    html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: right;">' + formatWeeklyUsageNumber(item.avg_daily_usage_4w, 4) + '</td>';
                    html += '</tr>';
                });
            }

            html += '</tbody></table></div>';
            html += '</div>';
            container.innerHTML = html;
        }

        function setWeeklyUsageView(viewName) {
            if (viewName !== 'summary' && viewName !== 'raw') {
                return;
            }
            currentWeeklyUsageView = viewName;
            if (currentWeeklyUsageData) {
                displayWeeklyUsageReport(currentWeeklyUsageData);
            }
        }

        function exportWeeklyUsageCSV() {
            if (!currentWeeklyUsageData) {
                alert('No weekly usage data to export');
                return;
            }

            const location = document.getElementById('weeklyUsageLocation').value;
            const startDate = document.getElementById('weeklyUsageStartDate').value;
            const endDate = document.getElementById('weeklyUsageEndDate').value;
            const includeZeroRows = getShowZeroRows('weeklyUsage');

            if (!location || !startDate || !endDate) {
                alert('Please select location/start/end first');
                return;
            }

            window.location.href = `/api/reports/weekly-usage/export?location=${encodeURIComponent(location)}&start_date=${encodeURIComponent(startDate)}&end_date=${encodeURIComponent(endDate)}&include_zero_rows=${includeZeroRows}`;
            
        }

        function generatePeriodUsageReport() {
            const location = document.getElementById('periodUsageLocation').value;
            const fromDate = document.getElementById('periodUsageFrom').value;
            const toDate = document.getElementById('periodUsageTo').value;
            const includeZeroRows = getShowZeroRows('periodUsage');
            const container = document.getElementById('periodUsageContent');

            if (!fromDate || !toDate) {
                container.innerHTML = '<div style="background:#fff3cd;color:#856404;padding:12px;border-radius:8px;">Please select both from and to dates.</div>';
                return;
            }
            if (fromDate > toDate) {
                container.innerHTML = '<div style="background:#f8d7da;color:#721c24;padding:12px;border-radius:8px;">From date must be before to date.</div>';
                return;
            }

            container.innerHTML = '<div style="background:#e3f2fd;color:#0d47a1;padding:12px;border-radius:8px;">Calculating usage from inventory counts...</div>';
            document.getElementById('exportPeriodUsageBtn').style.display = 'none';

            fetch('/api/reports/period-usage', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ location: location, from_date: fromDate, to_date: toDate, include_zero_rows: includeZeroRows })
            })
            .then(r => r.json())
            .then(data => {
                if (!data.success) {
                    container.innerHTML = '<div style="background:#f8d7da;color:#721c24;padding:12px;border-radius:8px;">Error: ' + (data.message || 'Failed to generate report') + '</div>';
                    return;
                }
                currentPeriodUsageData = data;
                usageViewMode = 'detail';
                displayPeriodUsageReport(data);
                if ((data.rows || []).length > 0) {
                    document.getElementById('exportPeriodUsageBtn').style.display = 'inline-block';
                }
            })
            .catch(err => {
                console.error(err);
                container.innerHTML = '<div style="background:#f8d7da;color:#721c24;padding:12px;border-radius:8px;">Error generating report. Check console.</div>';
            });
        }

        let usageViewMode = 'detail'; // 'detail' | 'summary'

        function displayPeriodUsageReport(data) {
            const container = document.getElementById('periodUsageContent');
            const rows = data.rows || [];
            const periods = data.periods || [];
            const countDates = data.count_dates_found || [];

            let html = '<div style="background:#f8f9fa;padding:20px;border-radius:10px;margin-top:10px;">';
            html += '<h3>Usage History \u2014 ' + escapeHtml(data.location || '') + '</h3>';
            html += '<p><strong>Range:</strong> ' + (data.from_date || '') + ' to ' + (data.to_date || '') + '</p>';
            html += '<p><strong>Count dates found:</strong> ' + countDates.length + ' &nbsp;|&nbsp; <strong>Periods:</strong> ' + periods.length + ' &nbsp;|&nbsp; <strong>Rows:</strong> ' + (data.total_rows || 0) + '</p>';

            if (data.message) {
                html += '<div style="background:#fff3cd;color:#856404;padding:12px;border-radius:8px;margin:10px 0;">' + escapeHtml(data.message) + '</div>';
                html += '</div>';
                container.innerHTML = html;
                return;
            }

            const flagged = rows.filter(r => r.discrepancy_flag);
            if (flagged.length > 0) {
                const uniqueProds = [...new Set(flagged.map(r => r.product_number))];
                html += '<div style="background:#f8d7da;border:2px solid #f5c6cb;color:#721c24;padding:12px;border-radius:8px;margin:10px 0;">';
                html += '&#9888;&#65039; <strong>' + flagged.length + ' discrepancy flag(s)</strong> across <strong>' + uniqueProds.length + ' product(s)</strong>. ';
                html += 'Ending inventory was higher than begin + orders received — possible unrecorded delivery or counting error. Highlighted red below.';
                html += '</div>';
            }

            if (rows.length === 0) {
                html += '<p style="color:#6c757d;">No rows to display.</p></div>';
                container.innerHTML = html;
                return;
            }

            // View toggle buttons
            html += '<div style="margin-bottom:12px;display:flex;gap:8px;align-items:center;">';
            html += '<span style="font-weight:600;color:#495057;">View:</span>';
            html += '<button onclick="switchUsageView(\\'detail\\')" id="usageViewDetailBtn" style="padding:6px 14px;border-radius:6px;border:2px solid #1e88e5;cursor:pointer;font-weight:600;background:' + (usageViewMode==='detail'?'#1e88e5':'white') + ';color:' + (usageViewMode==='detail'?'white':'#1e88e5') + ';">By Period</button>';
            html += '<button onclick="switchUsageView(\\'summary\\')" id="usageViewSummaryBtn" style="padding:6px 14px;border-radius:6px;border:2px solid #1e88e5;cursor:pointer;font-weight:600;background:' + (usageViewMode==='summary'?'#1e88e5':'white') + ';color:' + (usageViewMode==='summary'?'white':'#1e88e5') + ';">By Product (Month Total)</button>';
            html += '</div>';

            html += '<div id="usageTableContainer">';
            html += buildUsageTable(rows, usageViewMode);
            html += '</div>';
            html += '</div>';
            container.innerHTML = html;
        }

        function switchUsageView(mode) {
            usageViewMode = mode;
            if (!currentPeriodUsageData) return;
            const rows = currentPeriodUsageData.rows || [];
            // Update button styles
            ['detail','summary'].forEach(m => {
                const btn = document.getElementById('usageView' + (m==='detail'?'Detail':'Summary') + 'Btn');
                if (!btn) return;
                btn.style.background = (m === mode) ? '#1e88e5' : 'white';
                btn.style.color = (m === mode) ? 'white' : '#1e88e5';
            });
            document.getElementById('usageTableContainer').innerHTML = buildUsageTable(rows, mode);
        }

        function buildUsageTable(rows, mode) {
            const s = 'padding:8px;border:1px solid #dee2e6;';
            let html = '<div class="report-table-shell" style="margin-top:4px;">';

            if (mode === 'summary') {
                // Aggregate rows by product
                const productMap = {};
                rows.forEach(item => {
                    const pn = item.product_number;
                    if (!productMap[pn]) {
                        productMap[pn] = {
                            product_number: pn,
                            description: item.description,
                            group: item.group,
                            total_usage: 0,
                            total_days: 0,
                            periods_counted: 0,
                            any_discrepancy: false
                        };
                    }
                    productMap[pn].total_usage += (item.usage || 0);
                    productMap[pn].total_days += (item.days_in_period || 0);
                    productMap[pn].periods_counted += 1;
                    if (item.discrepancy_flag) productMap[pn].any_discrepancy = true;
                });
                const summaryRows = Object.values(productMap).sort((a, b) => a.description.localeCompare(b.description));

                html += '<table class="report-table" style="--report-header-bg:#1e88e5; --report-header-color:white;">';
                html += '<thead><tr>';
                ['Product #','Description','Group','Periods','Total Days','Total Usage','Avg Daily Rate','\u26a0'].forEach(h => {
                    const align = ['Periods','Total Days','Total Usage','Avg Daily Rate'].includes(h) ? 'right' : 'left';
                    html += '<th style="padding:8px;border:1px solid #dee2e6;text-align:' + align + ';">' + h + '</th>';
                });
                html += '</tr></thead><tbody>';

                summaryRows.forEach(item => {
                    const avgDaily = item.total_days > 0 ? Math.round(item.total_usage / item.total_days * 10000) / 10000 : 0;
                    const rowBg = item.any_discrepancy ? 'background:#fff0f0;' : '';
                    html += '<tr style="' + rowBg + '">';
                    html += '<td style="' + s + '">' + (item.product_number || '') + '</td>';
                    html += '<td style="' + s + '">' + escapeHtml(item.description || '') + '</td>';
                    html += '<td style="' + s + '">' + escapeHtml(item.group || '') + '</td>';
                    html += '<td style="' + s + 'text-align:right;">' + item.periods_counted + '</td>';
                    html += '<td style="' + s + 'text-align:right;">' + item.total_days + '</td>';
                    html += '<td style="' + s + 'text-align:right;font-weight:600;">' + Math.round(item.total_usage * 100) / 100 + '</td>';
                    html += '<td style="' + s + 'text-align:right;">' + avgDaily + '</td>';
                    html += '<td style="' + s + 'text-align:center;">' + (item.any_discrepancy ? '&#9888;&#65039;' : '') + '</td>';
                    html += '</tr>';
                });
                html += '</tbody></table>';
            } else {
                html += '<table class="report-table" style="--report-header-bg:#1e88e5; --report-header-color:white;">';
                html += '<thead><tr>';
                const headers = ['Product #','Description','Group','Period From','Period To','Days','Begin','Orders In','End','Raw Usage','Usage','Daily Rate','Avg Daily Rate','\u26a0'];
                const rightAlign = ['Days','Begin','Orders In','End','Raw Usage','Usage','Daily Rate','Avg Daily Rate'];
                headers.forEach(h => {
                    const align = rightAlign.includes(h) ? 'right' : 'left';
                    html += '<th style="padding:8px;border:1px solid #dee2e6;text-align:' + align + ';">' + h + '</th>';
                });
                html += '</tr></thead><tbody>';

                rows.forEach(item => {
                    const rowBg = item.discrepancy_flag ? 'background:#fff0f0;' : '';
                    html += '<tr style="' + rowBg + '">';
                    html += '<td style="' + s + '">' + (item.product_number || '') + '</td>';
                    html += '<td style="' + s + '">' + escapeHtml(item.description || '') + '</td>';
                    html += '<td style="' + s + '">' + escapeHtml(item.group || '') + '</td>';
                    html += '<td style="' + s + '">' + (item.period_from || '') + '</td>';
                    html += '<td style="' + s + '">' + (item.period_to || '') + '</td>';
                    html += '<td style="' + s + 'text-align:right;">' + (item.days_in_period || 0) + '</td>';
                    html += '<td style="' + s + 'text-align:right;">' + (item.beginning_inventory || 0) + '</td>';
                    html += '<td style="' + s + 'text-align:right;">' + (item.orders_received || 0) + '</td>';
                    html += '<td style="' + s + 'text-align:right;">' + (item.ending_inventory || 0) + '</td>';
                    const rawColor = item.discrepancy_flag ? 'color:#c0392b;font-weight:700;' : '';
                    html += '<td style="' + s + 'text-align:right;' + rawColor + '">' + (item.raw_usage || 0) + '</td>';
                    html += '<td style="' + s + 'text-align:right;font-weight:600;">' + (item.usage || 0) + '</td>';
                    html += '<td style="' + s + 'text-align:right;">' + (item.daily_rate || 0) + '</td>';
                    html += '<td style="' + s + 'text-align:right;">' + (item.avg_daily_rate || 0) + '</td>';
                    html += '<td style="' + s + 'text-align:center;">' + (item.discrepancy_flag ? '&#9888;&#65039;' : '') + '</td>';
                    html += '</tr>';
                });
                html += '</tbody></table>';
            }

            html += '</div>';
            return html;
        }

        function exportPeriodUsageCSV() {
            if (!currentPeriodUsageData) { alert('No data to export.'); return; }
            const location = document.getElementById('periodUsageLocation').value;
            const fromDate = document.getElementById('periodUsageFrom').value;
            const toDate = document.getElementById('periodUsageTo').value;
            fetch('/api/reports/period-usage/export', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ location: location, from_date: fromDate, to_date: toDate, include_zero_rows: getShowZeroRows('periodUsage') })
            })
            .then(r => r.blob())
            .then(blob => {
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = 'period_usage_' + location + '_' + fromDate + '_to_' + toDate + '.csv';
                a.click();
                URL.revokeObjectURL(url);
            })
            .catch(err => alert('Export failed: ' + err));
        }

        function generatePriceFluctuationReport() {
            ensureReportCardOpen('priceBody', 'priceChevron');
            const location = document.getElementById('priceReportLocation').value;
            const startDate = document.getElementById('priceReportStartDate').value;
            const endDate = document.getElementById('priceReportEndDate').value;
            const jumpThreshold = parseFloat(document.getElementById('priceJumpThreshold').value || '20');
            const container = document.getElementById('priceReportContent');

            if (startDate && endDate && startDate > endDate) {
                container.innerHTML = '<div style="background: #f8d7da; color: #721c24; padding: 12px; border-radius: 8px; margin-top: 10px;">Start date must be before end date.</div>';
                return;
            }

            container.innerHTML = '<div style="background: #e3f2fd; color: #0d47a1; padding: 12px; border-radius: 8px; margin-top: 10px;">Analyzing price fluctuations...</div>';

            const params = new URLSearchParams({
                location: location,
                jump_threshold_pct: String(jumpThreshold)
            });

            if (startDate) params.append('start_date', startDate);
            if (endDate) params.append('end_date', endDate);

            fetch('/api/reports/price-fluctuations?' + params.toString())
                .then(response => {
                    if (!response.ok) {
                        throw new Error('Request failed with status ' + response.status);
                    }
                    return response.json();
                })
                .then(data => {
                    if (!data.success) {
                        container.innerHTML = '<div style="background: #f8d7da; color: #721c24; padding: 12px; border-radius: 8px; margin-top: 10px;">Error: ' + (data.message || 'Failed to analyze prices') + '</div>';
                        return;
                    }

                    currentPriceFluctuationData = data;
                    displayPriceFluctuationReport(data);
                    document.getElementById('exportPriceReportBtn').style.display = 'inline-block';
                })
                .catch(error => {
                    console.error('Error generating price fluctuation report:', error);
                    container.innerHTML = '<div style="background: #f8d7da; color: #721c24; padding: 12px; border-radius: 8px; margin-top: 10px;">Error generating price fluctuation report. Check console/network and try again.</div>';
                });
        }

        function displayPriceFluctuationReport(data) {
            const container = document.getElementById('priceReportContent');
            let html = '<div style="background: #f8f9fa; padding: 20px; border-radius: 10px; margin-top: 20px;">';
            html += '<h3>Price Fluctuation Results</h3>';
            html += '<p><strong>Location:</strong> ' + (data.location === 'all' ? 'All Locations' : data.location) + '</p>';
            html += '<p><strong>Date Range:</strong> ' + (data.start_date || 'Earliest') + ' to ' + (data.end_date || 'Latest') + '</p>';
            html += '<p><strong>Irregular Threshold:</strong> ' + data.jump_threshold_pct + '%</p>';
            html += '<p><strong>Analyzed Price Points:</strong> ' + (data.analyzed_price_points || 0) + '</p>';
            html += '<p><strong>Products with Jumps:</strong> ' + (data.products_with_jumps || 0) + '</p>';
            html += '<p><strong>Total Irregular Jumps:</strong> ' + (data.total_irregular_jumps || 0) + '</p>';

            const events = data.events || [];
            if (events.length === 0) {
                html += '<p style="color: #6c757d; margin-top: 16px;">No irregular price jumps found for the selected settings.</p>';
                html += '</div>';
                container.innerHTML = html;
                return;
            }

            html += '<div class="report-table-shell" style="margin-top:16px;">';
            html += '<table class="report-table" style="--report-header-bg:#ff9800; --report-header-color:white;">';
            html += '<thead><tr>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: left;">Location</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: left;">Product #</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: left;">Description</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: left;">From Date</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: left;">To Date</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">From Price</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">To Price</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">% Change</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">Severity</th>';
            html += '</tr></thead><tbody>';

            events.forEach(item => {
                let severityColor = '#fff3cd';
                if (item.severity === 'high') severityColor = '#ffe0b2';
                if (item.severity === 'critical') severityColor = '#f8d7da';

                html += '<tr>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + item.location + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + item.product_number + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + escapeHtml(item.description || '') + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + item.from_date + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + item.to_date + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">$' + item.from_price + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">$' + item.to_price + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center; font-weight: bold;">' + item.pct_change + '%</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center; background: ' + severityColor + ';">' + item.severity + '</td>';
                html += '</tr>';
            });

            html += '</tbody></table></div></div>';
            container.innerHTML = html;
        }

        function exportPriceFluctuationCSV() {
            if (!currentPriceFluctuationData || !currentPriceFluctuationData.events) {
                alert('No price fluctuation data to export');
                return;
            }

            let csv = 'Location,Product Number,Description,Group,From Date,To Date,From Price,To Price,Percent Change,Direction,Severity\\n';
            currentPriceFluctuationData.events.forEach(item => {
                csv += '"' + String(item.location || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.product_number || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.description || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.group || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.from_date || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.to_date || '').replace(/"/g, '""') + '",';
                csv += '"' + (item.from_price || 0) + '",';
                csv += '"' + (item.to_price || 0) + '",';
                csv += '"' + (item.pct_change || 0) + '",';
                csv += '"' + String(item.direction || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.severity || '').replace(/"/g, '""') + '"\\n';
            });

            const blob = new Blob([csv], { type: 'text/csv' });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'price_fluctuation_report.csv';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            window.URL.revokeObjectURL(url);
        }

        function exportReportToCSV() {
            if (!currentReportData || !currentReportData.products) {
                alert('No report data to export');
                return;
            }
            
            // Keep products in CSV order (no sorting)
            const products = currentReportData.products;
            
            // Collect all unique dates and locations from both inventory and orders
            let allDates = new Map();
            products.forEach(product => {
                if (product.inventory_dates) {
                    product.inventory_dates.forEach(inv => {
                        if (!allDates.has(inv.date)) {
                            allDates.set(inv.date, new Map());
                        }
                        if (!allDates.get(inv.date).has(inv.location)) {
                            allDates.get(inv.date).set(inv.location, new Set());
                        }
                        allDates.get(inv.date).get(inv.location).add('inventory');
                    });
                }
                if (product.order_dates) {
                    product.order_dates.forEach(ord => {
                        if (!allDates.has(ord.date)) {
                            allDates.set(ord.date, new Map());
                        }
                        if (!allDates.get(ord.date).has(ord.location)) {
                            allDates.get(ord.date).set(ord.location, new Set());
                        }
                        allDates.get(ord.date).get(ord.location).add('order');
                    });
                }
            });
            
            // Sort dates
            let sortedDates = Array.from(allDates.keys()).sort();
            
            // Build CSV header
            let csv = 'Product Number,Description,Brand,Package Size,Group,Beginning Inventory,Total Orders,Ending Inventory,USAGE,Cases Required';
            sortedDates.forEach(date => {
                let locationTypes = allDates.get(date);
                let locations = Array.from(locationTypes.keys()).sort();
                locations.forEach(loc => {
                    let types = locationTypes.get(loc);
                    let label = types.has('inventory') && types.has('order') ? 'INV+ORD' : types.has('order') ? 'ORDER' : 'INV';
                    csv += `,"${date} (${loc}) ${label}"`;
                });
            });
            csv += '\\n';
            
            // Package size exceptions list
            const packageSizeExceptions = ['2725042', '2720977', '2725661', '5314208', '3408822', 
                                          '4558003', '2571705', '6911663', '1552124', '6083968', '7979586'];
            
            // Build CSV rows
            products.forEach(product => {
                // Check if product is in exception list
                const packageSize = packageSizeExceptions.includes(String(product.product_number)) 
                                  ? '1 unit' 
                                  : product.package_size;
                
                csv += `"${product.product_number}",`;
                csv += `"${product.description}",`;
                csv += `"${product.brand}",`;
                csv += `"${packageSize}",`;
                csv += `"${product.group}",`;
                csv += `"${product.beginning_inventory || 0}",`;
                csv += `"${product.total_orders || 0}",`;
                csv += `"${product.ending_inventory || 0}",`;
                csv += `"${product.usage || 0}",`;
                csv += `"${product.cases_required || 0}"`;
                
                // Create maps for inventory and orders
                let productInventory = new Map();
                let productOrders = new Map();
                
                if (product.inventory_dates) {
                    product.inventory_dates.forEach(inv => {
                        let key = inv.date + '|' + inv.location;
                        productInventory.set(key, inv.quantity);
                    });
                }
                
                if (product.order_dates) {
                    product.order_dates.forEach(ord => {
                        let key = ord.date + '|' + ord.location;
                        productOrders.set(key, ord.quantity);
                    });
                }
                
                // Fill in quantities for each date/location
                sortedDates.forEach(date => {
                    let locationTypes = allDates.get(date);
                    let locations = Array.from(locationTypes.keys()).sort();
                    locations.forEach(loc => {
                        let key = date + '|' + loc;
                        let types = locationTypes.get(loc);
                        
                        let invQty = productInventory.get(key);
                        let ordQty = productOrders.get(key);
                        
                        if (types.has('inventory') && types.has('order')) {
                            let invValue = invQty != null ? (invQty || 0) : '';
                            let ordValue = ordQty != null ? (ordQty || 0) : '';
                            csv += `,"${invValue} / ${ordValue}"`;
                        } else if (types.has('order')) {
                            csv += `,"${ordQty != null ? (ordQty || 0) : ''}"`;
                        } else {
                            csv += `,"${invQty != null ? (invQty || 0) : ''}"`;
                        }
                    });
                });
                
                csv += '\\n';
            });
            
            // Download CSV
            const blob = new Blob([csv], { type: 'text/csv' });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = `product_activity_${currentReportData.date_range.start}_to_${currentReportData.date_range.end}.csv`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            window.URL.revokeObjectURL(url);
        }

        function generateForecast() {
            const location = document.getElementById('forecastLocation').value;
            const targetDate = document.getElementById('forecastTargetDate').value;
            const lookbackDays = parseInt(document.getElementById('forecastLookbackDays').value || '56');
            const statusDiv = document.getElementById('forecastStatus');
            const contentDiv = document.getElementById('forecastContent');

            if (!targetDate) {
                alert('Please select a target order date');
                return;
            }

            statusDiv.style.display = 'block';
            statusDiv.style.background = '#d1ecf1';
            statusDiv.style.color = '#0c5460';
            statusDiv.textContent = 'Generating forecast...';
            contentDiv.innerHTML = '';
            document.getElementById('exportForecastBtn').style.display = 'none';

            fetch('/api/forecast/orders', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    location: location,
                    target_date: targetDate,
                    lookback_days: lookbackDays
                })
            })
            .then(response => response.json())
            .then(result => {
                if (!result.success) {
                    statusDiv.style.background = '#f8d7da';
                    statusDiv.style.color = '#721c24';
                    statusDiv.textContent = result.message || 'Unable to generate forecast.';
                    return;
                }

                lastForecastData = result;
                displayForecast(result);
                statusDiv.style.background = '#d4edda';
                statusDiv.style.color = '#155724';
                statusDiv.textContent = 'Forecast ready';
                document.getElementById('exportForecastBtn').style.display = 'inline-block';
            })
            .catch(error => {
                console.error('Forecast error:', error);
                statusDiv.style.background = '#f8d7da';
                statusDiv.style.color = '#721c24';
                statusDiv.textContent = 'Error generating forecast.';
            });
        }

        function displayForecast(data) {
            const contentDiv = document.getElementById('forecastContent');
            let rows = (data.results || []).filter(r => (r.predicted_demand || 0) > 0 || (r.recommended_order || 0) > 0);
            // Keep product-mix order from backend (do not sort by recommended order)

            let html = '<div style="background: #f8f9fa; padding: 20px; border-radius: 10px;">';
            html += '<h3>Forecast Summary</h3>';
            html += '<p><strong>Location:</strong> ' + data.location + '</p>';
            html += '<p><strong>Target Date:</strong> ' + data.target_date + '</p>';
            if (data.weekday_profile) {
                html += '<p><strong>Day Profile:</strong> ' + (data.weekday_profile.label || '') + ' (' + (data.weekday_profile.priority || 'normal') + ', x' + (data.weekday_profile.weight || 1.0) + ')</p>';
            }
            html += '<p><strong>Lookback:</strong> ' + data.lookback_days + ' days (from ' + data.history_start_date + ')</p>';
            html += '<p><strong>Latest Inventory Snapshot:</strong> ' + (data.latest_inventory_date || 'Not available') + '</p>';
            html += '<p><strong>Total Recommended Order:</strong> ' + (data.total_recommended_order || 0) + '</p>';
            html += '<p><strong>Total Recommended Order (Rounded Up):</strong> ' + (data.total_recommended_order_rounded || 0) + '</p>';
            html += '<p><strong>High Risk Products:</strong> ' + (data.high_risk_products || 0) + '</p>';

            if (data.data_health) {
                const health = data.data_health;
                let healthColor = '#d1ecf1';
                if (health.rating === 'excellent' || health.rating === 'good') healthColor = '#d4edda';
                if (health.rating === 'fair') healthColor = '#fff3cd';
                if (health.rating === 'low') healthColor = '#f8d7da';

                html += '<div style="margin-top: 15px; background: ' + healthColor + '; padding: 12px; border-radius: 8px;">';
                html += '<h4 style="margin: 0 0 8px 0;">Data Health: ' + (health.rating || 'unknown').toUpperCase() + '</h4>';
                html += '<p style="margin: 4px 0;"><strong>Order Days in Window:</strong> ' + (health.order_days_in_window || 0) + '</p>';
                html += '<p style="margin: 4px 0;"><strong>Products with History:</strong> ' + (health.products_with_history || 0) + ' (' + (health.history_coverage_pct || 0) + '%)</p>';
                html += '<p style="margin: 4px 0;"><strong>Products with Weekday Match:</strong> ' + (health.products_with_weekday_history || 0) + '</p>';
                html += '<p style="margin: 4px 0;"><strong>Inventory Snapshot Coverage:</strong> ' + (health.inventory_products_in_snapshot || 0) + ' products</p>';
                html += '<p style="margin: 4px 0;"><strong>Missing Inventory Products:</strong> ' + (health.missing_inventory_products || 0) + '</p>';
                html += '</div>';
            }

            if (rows.length === 0) {
                html += '<p style="color: #6c757d; margin-top: 20px;">No forecasted demand found for current settings.</p>';
                html += '</div>';
                contentDiv.innerHTML = html;
                return;
            }

            html += '<div class="report-table-shell" style="margin-top:20px;">';
            html += '<table class="report-table" style="--report-header-bg:#6f42c1; --report-header-color:white;">';
            html += '<thead><tr>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: left;">Product #</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: left;">Description</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: left;">Group</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">Predicted Demand</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">Current Inventory</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">Recommended Order</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">Rounded Up Order</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">Risk</th>';
            html += '<th style="padding: 10px; border: 1px solid #dee2e6; text-align: center;">Confidence</th>';
            html += '</tr></thead><tbody>';

            rows.forEach(item => {
                let riskColor = '#d4edda';
                if (item.risk_level === 'high') riskColor = '#f8d7da';
                if (item.risk_level === 'overstock') riskColor = '#fff3cd';

                html += '<tr>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + item.product_number + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + (item.description || '') + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + (item.group || '') + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">' + (item.predicted_demand || 0) + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">' + (item.current_inventory || 0) + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center; font-weight: bold;">' + (item.recommended_order || 0) + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center; font-weight: bold; color: #6f42c1;">' + (item.recommended_order_rounded || 0) + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center; background: ' + riskColor + ';">' + (item.risk_level || 'normal') + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">' + (item.confidence || 'low') + '</td>';
                html += '</tr>';
            });

            html += '</tbody></table></div></div>';
            contentDiv.innerHTML = html;
        }

        function exportForecastCSV() {
            if (!lastForecastData || !lastForecastData.results) {
                alert('No forecast data to export');
                return;
            }

            let csv = 'Product Number,Description,Brand,Group,Package Size,Predicted Demand,Current Inventory,Recommended Order,Rounded Up Order,Risk Level,Confidence,History Events,Weekday Events' + String.fromCharCode(10);
            lastForecastData.results.forEach(item => {
                csv += '"' + (item.product_number || '') + '",';
                csv += '"' + String(item.description || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.brand || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.group || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.package_size || '').replace(/"/g, '""') + '",';
                csv += '"' + (item.predicted_demand || 0) + '",';
                csv += '"' + (item.current_inventory || 0) + '",';
                csv += '"' + (item.recommended_order || 0) + '",';
                csv += '"' + (item.recommended_order_rounded || 0) + '",';
                csv += '"' + (item.risk_level || '') + '",';
                csv += '"' + (item.confidence || '') + '",';
                csv += '"' + (item.history_events || 0) + '",';
                csv += '"' + (item.weekday_events || 0) + '"\\n';
            });

            const blob = new Blob([csv], { type: 'text/csv' });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'order_forecast_' + lastForecastData.location + '_' + lastForecastData.target_date + '.csv';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            window.URL.revokeObjectURL(url);
        }
        
        function showMessage(message, type) {
            const msgDiv = document.getElementById('statusMessage');
            msgDiv.textContent = message;
            msgDiv.className = 'status-message ' + type;
            msgDiv.style.display = 'block';
            
            setTimeout(() => {
                msgDiv.style.display = 'none';
            }, 3000);
        }

        function clearTransferAnalysis() {
            document.getElementById('transferStatus').style.display = 'none';
            document.getElementById('transferContent').innerHTML = '';
            document.getElementById('exportTransferBtn').style.display = 'none';
            document.getElementById('exportTransferGroupedBtn').style.display = 'none';
            lastTransferData = null;
        }

        function analyzeTransferOpportunities() {
            const locationA = document.getElementById('transferLocationA').value;
            const locationB = document.getElementById('transferLocationB').value;
            const asOfDate = document.getElementById('transferAsOfDate').value;
            const lookbackDays = parseInt(document.getElementById('transferLookbackDays').value || '56');
            const statusDiv = document.getElementById('transferStatus');
            const contentDiv = document.getElementById('transferContent');

            if (!asOfDate) {
                alert('Please select an as-of date');
                return;
            }

            if (locationA === locationB) {
                alert('Please choose two different locations');
                return;
            }

            statusDiv.style.display = 'block';
            statusDiv.style.background = '#d1ecf1';
            statusDiv.style.color = '#0c5460';
            statusDiv.textContent = 'Analyzing transfer opportunities...';
            contentDiv.innerHTML = '';
            document.getElementById('exportTransferBtn').style.display = 'none';
            document.getElementById('exportTransferGroupedBtn').style.display = 'none';

            fetch('/api/transfers/analyze', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    location_a: locationA,
                    location_b: locationB,
                    as_of_date: asOfDate,
                    lookback_days: lookbackDays
                })
            })
            .then(response => response.json())
            .then(result => {
                if (!result.success) {
                    statusDiv.style.background = '#f8d7da';
                    statusDiv.style.color = '#721c24';
                    statusDiv.textContent = result.message || 'Unable to analyze transfer opportunities.';
                    return;
                }

                statusDiv.style.background = '#d4edda';
                statusDiv.style.color = '#155724';
                statusDiv.textContent = 'Transfer analysis ready';
                lastTransferData = result;
                displayTransferAnalysis(result);
                document.getElementById('exportTransferBtn').style.display = 'inline-block';
                document.getElementById('exportTransferGroupedBtn').style.display = 'inline-block';
            })
            .catch(error => {
                console.error('Transfer analysis error:', error);
                statusDiv.style.background = '#f8d7da';
                statusDiv.style.color = '#721c24';
                statusDiv.textContent = 'Error analyzing transfer opportunities.';
            });
        }

        function displayTransferAnalysis(data) {
            const contentDiv = document.getElementById('transferContent');
            const rows = data.recommendations || [];

            let html = '<div style="background: white; border: 1px solid #dee2e6; border-radius: 8px; padding: 12px;">';
            html += '<p><strong>As Of Date:</strong> ' + data.as_of_date + '</p>';
            html += '<p><strong>Lookback:</strong> ' + data.lookback_days + ' days</p>';
            html += '<p><strong>' + data.location_a + '</strong> latest inventory date: ' + (data.latest_inventory_date_a || 'Not available') + '</p>';
            html += '<p><strong>' + data.location_b + '</strong> latest inventory date: ' + (data.latest_inventory_date_b || 'Not available') + '</p>';
            html += '<p><strong>Total Suggested Transfers:</strong> ' + (data.total_recommendations || 0) + '</p>';
            html += '<p><strong>Total Transfer Quantity:</strong> ' + (data.total_transfer_qty || 0) + '</p>';

            if (rows.length === 0) {
                html += '<p style="color: #6c757d; margin-top: 10px;">No clear transfer opportunities found with current data.</p>';
                html += '</div>';
                contentDiv.innerHTML = html;
                return;
            }

            html += '<div class="report-table-shell" style="margin-top:12px;">';
            html += '<table class="report-table" style="--report-header-bg:#1976d2; --report-header-color:white;">';
            html += '<thead><tr>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">From</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">To</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">Product #</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: left;">Description</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">Transfer Qty</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">From Inv / Demand</th>';
            html += '<th style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">To Inv / Demand</th>';
            html += '</tr></thead><tbody>';

            rows.forEach(item => {
                html += '<tr>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + item.from_location + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + item.to_location + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + item.product_number + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6;">' + escapeHtml(item.description || '') + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center; font-weight: bold;">' + (item.transfer_qty || 0) + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">' + (item.from_inventory || 0) + ' / ' + (item.from_predicted_demand || 0) + '</td>';
                html += '<td style="padding: 8px; border: 1px solid #dee2e6; text-align: center;">' + (item.to_inventory || 0) + ' / ' + (item.to_predicted_demand || 0) + '</td>';
                html += '</tr>';
            });

            html += '</tbody></table></div></div>';
            contentDiv.innerHTML = html;
        }

        function exportTransferCSV() {
            if (!lastTransferData || !lastTransferData.recommendations) {
                alert('No transfer analysis data to export');
                return;
            }

            const newline = String.fromCharCode(10);
            let csv = 'As Of Date,Lookback Days,From Location,To Location,Product Number,Description,Group,Transfer Qty,From Inventory,From Predicted Demand,To Inventory,To Predicted Demand,Reason' + newline;
            lastTransferData.recommendations.forEach(item => {
                csv += '"' + (lastTransferData.as_of_date || '') + '",';
                csv += '"' + (lastTransferData.lookback_days || 0) + '",';
                csv += '"' + String(item.from_location || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.to_location || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.product_number || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.description || '').replace(/"/g, '""') + '",';
                csv += '"' + String(item.group || '').replace(/"/g, '""') + '",';
                csv += '"' + (item.transfer_qty || 0) + '",';
                csv += '"' + (item.from_inventory || 0) + '",';
                csv += '"' + (item.from_predicted_demand || 0) + '",';
                csv += '"' + (item.to_inventory || 0) + '",';
                csv += '"' + (item.to_predicted_demand || 0) + '",';
                csv += '"' + String(item.reason || '').replace(/"/g, '""') + '"' + newline;
            });

            const blob = new Blob([csv], { type: 'text/csv' });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'transfer_plan_' + (lastTransferData.as_of_date || 'date') + '.csv';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            window.URL.revokeObjectURL(url);
        }

        function exportTransferGroupedCSV() {
            if (!lastTransferData || !lastTransferData.recommendations) {
                alert('No transfer analysis data to export');
                return;
            }

            const recommendations = lastTransferData.recommendations || [];
            if (recommendations.length === 0) {
                alert('No transfer recommendations available to group');
                return;
            }

            const grouped = {};
            recommendations.forEach(item => {
                const key = item.from_location || 'Unknown';
                if (!grouped[key]) {
                    grouped[key] = [];
                }
                grouped[key].push(item);
            });

            const newline = String.fromCharCode(10);
            let csv = 'Transfer Plan (Grouped by From Location)' + newline;
            csv += 'As Of Date,"' + (lastTransferData.as_of_date || '') + '",Lookback Days,"' + (lastTransferData.lookback_days || 0) + '"' + newline + newline;

            const groupNames = Object.keys(grouped).sort();
            groupNames.forEach(groupName => {
                const items = grouped[groupName];
                const groupTotal = items.reduce((sum, row) => sum + (Number(row.transfer_qty) || 0), 0);

                csv += 'FROM LOCATION,"' + String(groupName).replace(/"/g, '""') + '",TOTAL TRANSFER QTY,"' + groupTotal + '"' + newline;
                csv += 'To Location,Product Number,Description,Group,Transfer Qty,From Inventory,From Predicted Demand,To Inventory,To Predicted Demand,Reason' + newline;

                items.forEach(item => {
                    csv += '"' + String(item.to_location || '').replace(/"/g, '""') + '",';
                    csv += '"' + String(item.product_number || '').replace(/"/g, '""') + '",';
                    csv += '"' + String(item.description || '').replace(/"/g, '""') + '",';
                    csv += '"' + String(item.group || '').replace(/"/g, '""') + '",';
                    csv += '"' + (item.transfer_qty || 0) + '",';
                    csv += '"' + (item.from_inventory || 0) + '",';
                    csv += '"' + (item.from_predicted_demand || 0) + '",';
                    csv += '"' + (item.to_inventory || 0) + '",';
                    csv += '"' + (item.to_predicted_demand || 0) + '",';
                    csv += '"' + String(item.reason || '').replace(/"/g, '""') + '"' + newline;
                });

                csv += newline;
            });

            const blob = new Blob([csv], { type: 'text/csv' });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'transfer_plan_grouped_' + (lastTransferData.as_of_date || 'date') + '.csv';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            window.URL.revokeObjectURL(url);
        }

        // Product Management Functions
        function displayProductList() {
            // Add timestamp to prevent caching
            fetch('/api/products?t=' + new Date().getTime())
                .then(response => response.json())
                .then(data => {
                    currentProducts = data;
                    const tbody = document.getElementById('productManagementTableBody');
                    tbody.innerHTML = '';
                    
                    // Display products in the same order as they appear in Enter Inventory (CSV order)
                    currentProducts.forEach((product, index) => {
                        const row = tbody.insertRow();
                        row.draggable = true;
                        row.dataset.productNumber = product['Product Number'];
                        row.style.cursor = 'move';
                        
                        // Safely escape HTML entities
                        function escapeHtml(str) {
                            const div = document.createElement('div');
                            div.textContent = str;
                            return div.innerHTML;
                        }
                        
                        const productNum = escapeHtml(product['Product Number']);
                        const productDesc = escapeHtml(product['Product Description'] || '');
                        const productBrand = escapeHtml(product['Product Brand'] || '');
                        const productPackage = escapeHtml(product['Product Package Size'] || '');
                        const subFor = escapeHtml(getSubParentDisplay(product) || '');
                        const caseCountType = product['Case Count Type'] || 'No';
                        const caseCountChecked = caseCountType.toUpperCase() === 'YES' ? 'checked' : '';
                        
                        row.innerHTML = '<td style="font-weight: bold; color: #667eea; text-align: center;">&#128070; ' + (index + 1) + '</td>' +
                            '<td><span style="background: #e9ecef; padding: 4px 8px; border-radius: 4px; font-size: 0.85em; font-weight: 600;">' + 
                            (product['Group Name'] || 'OTHER') + '</span></td>' +
                            '<td>' + (subFor || '<span style="color: #999;">-</span>') + '</td>' +
                            '<td>' + productNum + '</td>' +
                            '<td>' + productDesc + '</td>' +
                            '<td>' + productBrand + '</td>' +
                            '<td>' + productPackage + '</td>' +
                            '<td style="text-align: center;">' +
                            '<input type="checkbox" class="case-count-checkbox" data-product-num="' + productNum + '" ' + caseCountChecked + ' ' +
                            'onchange="toggleCaseCount(&quot;' + productNum + '&quot;, this.checked)" ' +
                            'title="When checked, invoice quantities stay as case count (not multiplied)" ' +
                            'style="width: 20px; height: 20px; cursor: pointer;" ondragstart="event.stopPropagation()">' +
                            '</td>' +
                            '<td class="action-buttons">' +
                            '<button class="btn btn-primary edit-product-btn" style="padding: 8px 15px;" ondragstart="event.stopPropagation()">&#9999; Edit</button>' +
                            '<button class="btn btn-danger delete-product-btn" style="padding: 8px 15px;" ondragstart="event.stopPropagation()">&#128465; Delete</button>' +
                            '</td>';
                        
                        // Add drag event listeners
                        row.addEventListener('dragstart', handleDragStart);
                        row.addEventListener('dragover', handleDragOver);
                        row.addEventListener('drop', handleDrop);
                        row.addEventListener('dragend', handleDragEnd);
                        
                        // Add click listeners to buttons (no inline onclick!)
                        const editBtn = row.querySelector('.edit-product-btn');
                        const deleteBtn = row.querySelector('.delete-product-btn');
                        
                        editBtn.addEventListener('click', function(e) {
                            e.stopPropagation();
                            editProductByNumber(product['Product Number']);
                        });
                        
                        deleteBtn.addEventListener('click', function(e) {
                            e.stopPropagation();
                            deleteProduct(product['Product Number']);
                        });
                    });
                })
                .catch(error => console.error('Error loading products:', error));
        }
        
        function filterProductList() {
            const searchTerm = document.getElementById('productSearchBox').value.toLowerCase();
            const rows = document.getElementById('productManagementTableBody').rows;
            
            for (let row of rows) {
                const text = row.textContent.toLowerCase();
                row.style.display = text.includes(searchTerm) ? '' : 'none';
            }
        }
        
        function showAddProductForm() {
            document.getElementById('addProductForm').style.display = 'block';
            document.getElementById('newProductNum').value = '';
            document.getElementById('newDescription').value = '';
            document.getElementById('newBrand').value = '';
            document.getElementById('newPackageSize').value = '';
            document.getElementById('newGroupName').value = '';
            document.getElementById('insertPosition').value = '';
        }
        
        function hideAddProductForm() {
            document.getElementById('addProductForm').style.display = 'none';
        }
        
        function addProduct() {
            const insertPosition = document.getElementById('insertPosition').value;
            const data = {
                product_number: document.getElementById('newProductNum').value,
                description: document.getElementById('newDescription').value,
                brand: document.getElementById('newBrand').value,
                package_size: document.getElementById('newPackageSize').value,
                group_name: document.getElementById('newGroupName').value || 'OTHER',
                insert_position: insertPosition ? parseInt(insertPosition) : null
            };
            
            if (!data.product_number || !data.description) {
                alert('Product Number and Description are required');
                return;
            }
            
            fetch('/api/products/add', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(data)
            })
            .then(response => response.json())
            .then(result => {
                if (result.success) {
                    hideAddProductForm();
                    displayProductList();
                    loadProducts(); // Refresh main inventory table
                    alert(result.message);
                } else {
                    alert('Error: ' + result.message);
                }
            })
            .catch(error => console.error('Error adding product:', error));
        }
        
        function toggleCaseCount(productNumber, isChecked) {
            const product = currentProducts.find(p => String(p['Product Number']) === String(productNumber));
            if (!product) return;
            
            fetch('/api/products/update-case-count', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    product_number: productNumber,
                    case_count_type: isChecked ? 'Yes' : 'No'
                })
            })
            .then(response => response.json())
            .then(result => {
                if (result.success) {
                    console.log('Case Count Type updated for product ' + productNumber);
                    // Update local data
                    product['Case Count Type'] = isChecked ? 'Yes' : 'No';
                } else {
                    alert('Error updating Case Count Type: ' + result.message);
                    // Revert checkbox
                    const checkbox = document.querySelector('.case-count-checkbox[data-product-num="' + productNumber + '"]');
                    if (checkbox) checkbox.checked = !isChecked;
                }
            })
            .catch(error => {
                console.error('Error updating Case Count Type:', error);
                alert('Error updating Case Count Type');
                // Revert checkbox
                const checkbox = document.querySelector('.case-count-checkbox[data-product-num="' + productNumber + '"]');
                if (checkbox) checkbox.checked = !isChecked;
            });
        }
        
        function editProduct(product) {
            openProductEditorModal(product['Product Number']);
        }
        
        function editProductByNumber(productNumber) {
            // Find the product from currentProducts array
            const product = currentProducts.find(p => String(p['Product Number']) === String(productNumber));
            if (product) {
                editProduct(product);
            } else {
                alert('Product not found');
            }
        }
        
        function deleteProduct(productNum) {
            if (!confirm('Delete product ' + productNum + '?')) return;
            
            fetch('/api/products/delete', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({product_number: productNum})
            })
            .then(response => response.json())
            .then(result => {
                if (result.success) {
                    displayProductList();
                    loadProducts();
                    alert(result.message);
                } else {
                    alert('Error: ' + result.message);
                }
            })
            .catch(error => console.error('Error deleting product:', error));
        }
        
        function uploadCSV() {
            const fileInput = document.getElementById('uploadCSV');
            const file = fileInput.files[0];
            
            if (!file) return;
            
            const formData = new FormData();
            formData.append('file', file);
            
            fetch('/api/products/upload', {
                method: 'POST',
                body: formData
            })
            .then(response => response.json())
            .then(result => {
                if (result.success) {
                    displayProductList();
                    loadProducts();
                    alert(result.message + '\\nProducts loaded: ' + result.product_count);
                } else {
                    alert('Error: ' + result.message);
                }
                fileInput.value = '';
            })
            .catch(error => {
                console.error('Error uploading CSV:', error);
                fileInput.value = '';
            });
        }
        
        function viewProductHistory() {
            fetch('/api/products/history')
                .then(response => response.json())
                .then(result => {
                    if (result.success) {
                        if (result.files.length === 0) {
                            alert('No backup history found');
                        } else {
                            alert('Product List Backups:\\n\\n' + result.files.join('\\n'));
                        }
                    } else {
                        alert('Error: ' + result.message);
                    }
                })
                .catch(error => console.error('Error loading history:', error));
        }
        
        // Inventory Upload Functions
        function uploadInventoryCSV() {
            const fileInput = document.getElementById('uploadInventoryCSV');
            const files = Array.from(fileInput.files);
            const location = document.getElementById('uploadLocation').value;
            const inventoryDate = document.getElementById('uploadInventoryDate').value;
            const statusDiv = document.getElementById('uploadStatus');
            const fileNameSpan = document.getElementById('selectedFileName');

            if (!files.length) return;

            fileNameSpan.textContent = files.length === 1 ? files[0].name : files.length + ' files selected';

            statusDiv.style.display = 'block';
            statusDiv.style.background = '#d1ecf1';
            statusDiv.style.color = '#0c5460';
            statusDiv.innerHTML = '&#9203; Uploading ' + files.length + ' file(s)...';

            // Upload files one at a time, collecting results
            const results = [];
            let totalMatched = 0;
            let totalUnmatched = 0;
            let totalDates = 0;

            function uploadNext(index) {
                if (index >= files.length) {
                    // All done — render summary
                    const allSuccess = results.every(r => r.success);
                    statusDiv.style.background = allSuccess ? '#d4edda' : '#fff3cd';
                    statusDiv.style.color = allSuccess ? '#155724' : '#856404';

                    let html = (allSuccess ? '&#9989;' : '&#9888;') +
                        ' Finished uploading ' + files.length + ' file(s). ' +
                        totalMatched + ' total matched rows across ' + totalDates + ' date(s).';

                    if (totalUnmatched > 0) {
                        html += ' <strong>' + totalUnmatched + ' unmatched product(s)</strong> across all files.';
                    }

                    html += '<table style="margin-top:10px;width:100%;border-collapse:collapse;font-size:0.9em">' +
                        '<tr style="background:#e9ecef"><th style="padding:5px 8px;text-align:left">File</th>' +
                        '<th style="padding:5px 8px;text-align:center">Status</th>' +
                        '<th style="padding:5px 8px;text-align:center">Dates</th>' +
                        '<th style="padding:5px 8px;text-align:center">Matched</th>' +
                        '<th style="padding:5px 8px;text-align:left">Note</th></tr>';

                    results.forEach(r => {
                        const bg = r.success ? '' : 'background:#f8d7da';
                        const icon = r.success ? '&#9989;' : '&#10060;';
                        html += '<tr style="border-top:1px solid #dee2e6;' + bg + '">' +
                            '<td style="padding:4px 8px">' + r.fileName + '</td>' +
                            '<td style="padding:4px 8px;text-align:center">' + icon + '</td>' +
                            '<td style="padding:4px 8px;text-align:center">' + (r.saved_dates_count || 0) + '</td>' +
                            '<td style="padding:4px 8px;text-align:center">' + (r.matched_count || 0) + '</td>' +
                            '<td style="padding:4px 8px;font-size:0.85em;color:#6c757d">' + (r.note || '') + '</td>' +
                            '</tr>';
                    });
                    html += '</table>';
                    statusDiv.innerHTML = html;

                    loadInventoriesList();
                    setTimeout(() => {
                        fileInput.value = '';
                        fileNameSpan.textContent = '';
                    }, 500);
                    return;
                }

                const file = files[index];
                statusDiv.innerHTML = '&#9203; Uploading file ' + (index + 1) + ' of ' + files.length + ': <em>' + file.name + '</em>...';

                const formData = new FormData();
                formData.append('file', file);
                formData.append('location', location);
                if (inventoryDate) formData.append('inventory_date', inventoryDate);

                fetch('/api/inventory/upload', { method: 'POST', body: formData })
                    .then(r => r.json())
                    .then(result => {
                        result.fileName = file.name;
                        if (result.success) {
                            totalMatched += result.matched_count || 0;
                            totalUnmatched += result.unmatched_count || 0;
                            totalDates += result.saved_dates_count || 0;
                            const parts = [];
                            if (result.saved_dates && result.saved_dates.length) parts.push(result.saved_dates.slice(0,3).join(', '));
                            if (result.invalid_date_rows > 0) parts.push(result.invalid_date_rows + ' row(s) skipped');
                            result.note = parts.join(' | ');
                        } else {
                            result.note = result.message;
                        }
                        results.push(result);
                        uploadNext(index + 1);
                    })
                    .catch(err => {
                        results.push({ fileName: file.name, success: false, note: err.message, matched_count: 0, saved_dates_count: 0 });
                        uploadNext(index + 1);
                    });
            }

            uploadNext(0);
        }
        
        // Order Management Functions
        function uploadOrderCSV() {
            const fileInput = document.getElementById('uploadOrderCSV');
            const file = fileInput.files[0];
            const location = document.getElementById('orderLocation').value;
            const orderDate = document.getElementById('orderDate').value;
            
            if (!file) return;
            
            if (!orderDate) {
                alert('Please select an order date');
                return;
            }
            
            const formData = new FormData();
            formData.append('file', file);
            formData.append('location', location);
            formData.append('order_date', orderDate);
            
            fetch('/api/orders/upload', {
                method: 'POST',
                body: formData
            })
            .then(response => response.json())
            .then(result => {
                if (result.success) {
                    alert(result.message + '\\nOrders loaded: ' + result.order_count);
                } else {
                    alert('Error: ' + result.message);
                }
                fileInput.value = '';
            })
            .catch(error => {
                console.error('Error uploading orders:', error);
                alert('Error uploading orders');
                fileInput.value = '';
            });
        }
        
        function uploadInvoiceCSV() {
            const fileInput = document.getElementById('uploadInvoiceCSV');
            const file = fileInput.files[0];
            const location = document.getElementById('invoiceLocation').value;
            const statusDiv = document.getElementById('invoiceUploadStatus');
            const fileNameSpan = document.getElementById('invoiceFileName');
            
            if (!file) return;
            
            // Auto-fill delivery date from filename if not already set
            const dateField = document.getElementById('deliveryDate');
            if (!dateField.value) {
                dateField.value = dateFromFilename(file.name);
            }
            const deliveryDate = dateField.value;
            
            // Show selected file name
            fileNameSpan.textContent = 'Selected: ' + file.name;
            
            if (!deliveryDate) {
                statusDiv.style.display = 'block';
                statusDiv.style.background = '#f8d7da';
                statusDiv.style.color = '#721c24';
                statusDiv.innerHTML = '&#9888; Please select a delivery date before uploading.';
                return;
            }
            
            // Show loading status
            statusDiv.style.display = 'block';
            statusDiv.style.background = '#d1ecf1';
            statusDiv.style.color = '#0c5460';
            statusDiv.innerHTML = '&#8987; Uploading invoice...';
            
            const formData = new FormData();
            formData.append('file', file);
            formData.append('location', location);
            formData.append('delivery_date', deliveryDate);
            
            fetch('/api/orders/upload-invoice', {
                method: 'POST',
                body: formData
            })
            .then(response => response.json())
            .then(result => {
                if (result.success) {
                    statusDiv.style.background = '#d4edda';
                    statusDiv.style.color = '#155724';
                    
                    let message = '&#9989; ' + result.message;
                    message += '<br><strong>Total Items:</strong> ' + result.total_items;
                    message += '<br><strong>Matched Products:</strong> ' + result.matched_count;
                    
                    if (result.new_products_created > 0) {
                        message += '<br><strong style="color: #0056b3;">&#127381; New Products Created:</strong> ' + result.new_products_created;
                        if (result.new_product_numbers && result.new_product_numbers.length > 0) {
                            message += '<br><small>Product Numbers: ' + result.new_product_numbers.join(', ') + '</small>';
                        }
                        message += '<br><small>New products were added to the bottom of your product list with Group = &quot;Unassigned&quot; so they can be reviewed in Manage Products.</small>';
                    }
                    
                    if (result.unmatched_count > 0) {
                        message += '<br><strong>Unmatched Products:</strong> ' + result.unmatched_count;
                        if (result.unmatched_products && result.unmatched_products.length > 0) {
                            message += '<br><small>First few unmatched: ' + result.unmatched_products.join(', ') + '</small>';
                        }
                    }

                    statusDiv.innerHTML = message;
                    
                    // Reload products list to show new products
                    if (result.new_products_created > 0) {
                        setTimeout(() => {
                            loadProducts();
                        }, 1000);
                    }
                    
                    // Refresh invoice history if visible
                    setTimeout(() => {
                        loadInvoiceHistory();
                    }, 1000);
                } else {
                    statusDiv.style.background = '#f8d7da';
                    statusDiv.style.color = '#721c24';
                    statusDiv.innerHTML = '&#10060; Error: ' + result.message;
                }
                fileInput.value = '';
                fileNameSpan.textContent = '';
            })
            .catch(error => {
                console.error('Error uploading invoice:', error);
                statusDiv.style.background = '#f8d7da';
                statusDiv.style.color = '#721c24';
                statusDiv.innerHTML = '&#10060; Error uploading file: ' + error.message;
                fileInput.value = '';
                fileNameSpan.textContent = '';
            });
        }
        
        // Bulk Upload Functions
        let bulkInvoices = [];

        // Parse YYYYMMDD from the start of a filename -> "YYYY-MM-DD"
        function dateFromFilename(filename) {
            const m = filename.match(/^(\\d{4})(\\d{2})(\\d{2})/);
            if (m) return `${m[1]}-${m[2]}-${m[3]}`;
            return new Date().toISOString().split('T')[0]; // fallback: today
        }
        
        function showSingleUpload() {
            document.getElementById('singleUploadSection').style.display = 'block';
            document.getElementById('bulkUploadSection').style.display = 'none';
        }
        
        function showBulkUpload() {
            document.getElementById('singleUploadSection').style.display = 'none';
            document.getElementById('bulkUploadSection').style.display = 'block';
        }
        
        function addBulkInvoices(input) {
            const files = Array.from(input.files);
            const remaining = 20 - bulkInvoices.length;
            
            if (files.length > remaining) {
                alert(`You can only add ${remaining} more invoice(s). Maximum is 20 total.`);
                files.splice(remaining);
            }
            
            files.forEach(file => {
                if (file.name.endsWith('.csv')) {
                    bulkInvoices.push({
                        file: file,
                        date: dateFromFilename(file.name), // Parse date from filename
                        id: Date.now() + Math.random()
                    });
                }
            });
            
            input.value = ''; // Reset file input
            renderBulkInvoiceList();
        }
        
        function renderBulkInvoiceList() {
            const listDiv = document.getElementById('bulkInvoiceList');
            const countSpan = document.getElementById('invoiceCount');
            
            countSpan.textContent = bulkInvoices.length;
            
            if (bulkInvoices.length === 0) {
                listDiv.innerHTML = '<p style="color: #999; text-align: center; padding: 20px;">No invoices added yet. Click "Add Invoice" to get started.</p>';
                return;
            }
            
            let html = '<table style="width: 100%; border-collapse: collapse;">';
            html += '<thead><tr style="background: #f8f9fa; border-bottom: 2px solid #dee2e6;">';
            html += '<th style="padding: 10px; text-align: left;">#</th>';
            html += '<th style="padding: 10px; text-align: left;">File Name</th>';
            html += '<th style="padding: 10px; text-align: left;">Delivery Date</th>';
            html += '<th style="padding: 10px; text-align: center;">Action</th>';
            html += '</tr></thead><tbody>';
            
            bulkInvoices.forEach((invoice, index) => {
                html += `<tr style="border-bottom: 1px solid #dee2e6;">`;
                html += `<td style="padding: 10px;">${index + 1}</td>`;
                html += `<td style="padding: 10px;"><span style="color: #2196f3;">&#128196;</span> ${invoice.file.name}</td>`;
                html += `<td style="padding: 10px;">
                    <input type="date" value="${invoice.date}" 
                           onchange="updateInvoiceDate(${index}, this.value)"
                           style="padding: 5px; border: 1px solid #dee2e6; border-radius: 4px;">
                </td>`;
                html += `<td style="padding: 10px; text-align: center;">
                    <button onclick="removeBulkInvoice(${index})" 
                            style="background: #f44336; color: white; border: none; padding: 5px 10px; border-radius: 4px; cursor: pointer;">
                        &#128465; Remove
                    </button>
                </td>`;
                html += `</tr>`;
            });
            
            html += '</tbody></table>';
            listDiv.innerHTML = html;
        }
        
        function updateInvoiceDate(index, newDate) {
            if (bulkInvoices[index]) {
                bulkInvoices[index].date = newDate;
            }
        }
        
        function removeBulkInvoice(index) {
            bulkInvoices.splice(index, 1);
            renderBulkInvoiceList();
        }
        
        function clearBulkInvoices() {
            if (bulkInvoices.length > 0) {
                if (confirm(`Clear all ${bulkInvoices.length} invoice(s)?`)) {
                    bulkInvoices = [];
                    renderBulkInvoiceList();
                    document.getElementById('bulkUploadStatus').style.display = 'none';
                }
            }
        }
        
        async function processBulkUpload() {
            if (bulkInvoices.length === 0) {
                alert('Please add at least one invoice first.');
                return;
            }
            
            // Check if all dates are set
            const missingDates = bulkInvoices.filter(inv => !inv.date);
            if (missingDates.length > 0) {
                alert('Please set delivery dates for all invoices.');
                return;
            }
            
            const location = document.getElementById('bulkInvoiceLocation').value;
            const statusDiv = document.getElementById('bulkUploadStatus');
            
            statusDiv.style.display = 'block';
            statusDiv.style.background = '#d1ecf1';
            statusDiv.style.color = '#0c5460';
            statusDiv.innerHTML = `&#8987; Processing ${bulkInvoices.length} invoice(s)...<br><div id="bulkProgress"></div>`;
            
            let successCount = 0;
            let failCount = 0;
            let results = [];
            
            for (let i = 0; i < bulkInvoices.length; i++) {
                const invoice = bulkInvoices[i];
                const progressDiv = document.getElementById('bulkProgress');
                progressDiv.innerHTML = `Processing ${i + 1} of ${bulkInvoices.length}: ${invoice.file.name}...`;
                
                try {
                    const formData = new FormData();
                    formData.append('file', invoice.file);
                    formData.append('location', location);
                    formData.append('delivery_date', invoice.date);
                    
                    const response = await fetch('/api/orders/upload-invoice', {
                        method: 'POST',
                        body: formData
                    });
                    
                    const result = await response.json();
                    
                    if (result.success) {
                        successCount++;
                        results.push({
                            filename: invoice.file.name,
                            date: invoice.date,
                            success: true,
                            matched: result.matched_count,
                            total: result.total_items,
                            newProducts: result.new_products_created || 0
                        });
                    } else {
                        failCount++;
                        results.push({
                            filename: invoice.file.name,
                            date: invoice.date,
                            success: false,
                            error: result.message
                        });
                    }
                } catch (error) {
                    failCount++;
                    results.push({
                        filename: invoice.file.name,
                        date: invoice.date,
                        success: false,
                        error: error.message
                    });
                }
            }
            
            // Display results
            let html = `<h4 style="margin-top: 15px;">&#9989; Bulk Upload Complete!</h4>`;
            html += `<p><strong>Successful:</strong> ${successCount} | <strong>Failed:</strong> ${failCount}</p>`;
            html += '<div style="max-height: 300px; overflow-y: auto; background: white; padding: 10px; border-radius: 5px; margin-top: 10px;">';
            
            results.forEach(result => {
                if (result.success) {
                    html += `<div style="padding: 8px; margin: 5px 0; background: #d4edda; border-left: 4px solid #28a745; border-radius: 4px;">`;
                    html += `<strong style="color: #155724;">&#9989; ${result.filename}</strong><br>`;
                    html += `<small>Date: ${result.date} | Matched: ${result.matched}/${result.total} products`;
                    if (result.newProducts > 0) {
                        html += ` | <span style="color: #0056b3;">+${result.newProducts} new</span>`;
                    }
                    html += `</small></div>`;
                } else {
                    html += `<div style="padding: 8px; margin: 5px 0; background: #f8d7da; border-left: 4px solid #dc3545; border-radius: 4px;">`;
                    html += `<strong style="color: #721c24;">&#10060; ${result.filename}</strong><br>`;
                    html += `<small>Date: ${result.date} | Error: ${result.error}</small></div>`;
                }
            });
            
            html += '</div>';
            
            statusDiv.style.background = successCount > 0 ? '#d4edda' : '#f8d7da';
            statusDiv.style.color = successCount > 0 ? '#155724' : '#721c24';
            statusDiv.innerHTML = html;
            
            // Clear the list if all successful
            if (failCount === 0) {
                bulkInvoices = [];
                renderBulkInvoiceList();
            }
            
            // Reload products and history
            if (successCount > 0) {
                setTimeout(() => {
                    loadProducts();
                    loadInvoiceHistory();
                }, 1000);
            }
        }
        
        function calculateOrder() {
            const location = document.getElementById('calcLocation').value;
            const orderDate = document.getElementById('calcOrderDate').value;
            const inventoryDate = document.getElementById('calcInventoryDate').value;
            
            if (!orderDate || !inventoryDate) {
                alert('Please select both order date and inventory date');
                return;
            }
            
            fetch('/api/orders/calculate', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    location: location,
                    order_date: orderDate,
                    inventory_date: inventoryDate
                })
            })
            .then(response => response.json())
            .then(result => {
                if (result.success) {
                    lastCalculatedOrder = result;
                    displayOrderResults(result);
                } else {
                    alert('Error: ' + result.message);
                }
            })
            .catch(error => {
                console.error('Error calculating order:', error);
                alert('Error calculating order');
            });
        }
        
        function displayOrderResults(result) {
            const resultsDiv = document.getElementById('orderResults');
            const summaryDiv = document.getElementById('orderSummary');
            const detailsDiv = document.getElementById('orderDetails');
            
            // Show summary
            summaryDiv.innerHTML = '<div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px; margin-bottom: 20px;">' +
                '<div style="background: white; padding: 15px; border-radius: 8px; border: 2px solid #667eea;">' +
                '<h4 style="margin: 0 0 10px 0; color: #667eea;">Order Total</h4>' +
                '<p style="font-size: 2em; margin: 0; font-weight: bold;">' + Math.round(result.order_total) + '</p>' +
                '</div>' +
                '<div style="background: white; padding: 15px; border-radius: 8px; border: 2px solid #ffc107;">' +
                '<h4 style="margin: 0 0 10px 0; color: #ffc107;">Inventory Total</h4>' +
                '<p style="font-size: 2em; margin: 0; font-weight: bold;">' + Math.round(result.inventory_total) + '</p>' +
                '</div>' +
                '<div style="background: white; padding: 15px; border-radius: 8px; border: 2px solid #28a745;">' +
                '<h4 style="margin: 0 0 10px 0; color: #28a745;">Official Order</h4>' +
                '<p style="font-size: 2em; margin: 0; font-weight: bold;">' + Math.round(result.official_total) + '</p>' +
                '</div>' +
                '</div>';
            
            // Show detailed order
            let detailsHTML = '<table class="product-table"><thead><tr>' +
                '<th>Product #</th><th>Description</th><th>Order Est.</th>' +
                '<th>Inventory</th><th>Official Order</th></tr></thead><tbody>';
            
            for (let productNum in result.official_order) {
                const product = currentProducts.find(p => String(p['Product Number']) === String(productNum));
                const officialQty = result.official_order[productNum];
                
                if (product && officialQty > 0) {
                    detailsHTML += '<tr>' +
                        '<td>' + productNum + '</td>' +
                        '<td>' + (product['Product Description'] || '') + '</td>' +
                        '<td>-</td>' +
                        '<td>-</td>' +
                        '<td><strong>' + officialQty + '</strong></td>' +
                        '</tr>';
                }
            }
            
            detailsHTML += '</tbody></table>';
            detailsDiv.innerHTML = detailsHTML;
            
            resultsDiv.style.display = 'block';
        }
        
        function exportOfficialOrder() {
            if (!lastCalculatedOrder) {
                alert('Please calculate an order first');
                return;
            }
            
            // Create CSV content
            let csv = 'Product Number,Product Description,Official Order Quantity\\n';
            
            for (let productNum in lastCalculatedOrder.official_order) {
                const product = currentProducts.find(p => String(p['Product Number']) === String(productNum));
                const qty = lastCalculatedOrder.official_order[productNum];
                
                if (product && qty > 0) {
                    const desc = (product['Product Description'] || '').replace(/,/g, ' ');
                    csv += productNum + ',' + desc + ',' + qty + '\\n';
                }
            }
            
            // Download CSV
            const blob = new Blob([csv], { type: 'text/csv' });
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = 'official_order_' + document.getElementById('calcLocation').value + '_' + 
                         document.getElementById('calcOrderDate').value + '.csv';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            window.URL.revokeObjectURL(url);
        }
        
        function loadInvoiceHistory() {
            const errMsg = msg => {
                // Show the error inside both location panels
                document.getElementById('invoiceHistoryKingsville').innerHTML =
                    '<p style="color: #d32f2f;">' + msg + '</p>';
                document.getElementById('invoiceHistoryAlice').innerHTML =
                    '<p style="color: #d32f2f;">' + msg + '</p>';
            };
            fetch('/api/invoices/import-log')
                .then(response => response.json())
                .then(result => {
                    if (result.success) {
                        displayInvoiceHistory(result.imports);
                    } else {
                        errMsg('Error loading import history: ' + result.message);
                    }
                })
                .catch(error => {
                    console.error('Error loading invoice history:', error);
                    errMsg('Error loading import history');
                });
        }
        
        function displayInvoiceHistory(imports) {
            // Group all imports by location name
            const byLocation = {};
            imports.forEach(imp => {
                const loc = (imp.location || 'Unknown').trim();
                if (!byLocation[loc]) byLocation[loc] = [];
                byLocation[loc].push(imp);
            });

            // Build a table HTML string for one location's array of imports.
            // headerColor is the sticky header background (matches the location banner).
            function buildLocationTable(locImports, headerColor) {
                if (locImports.length === 0) {
                    return '<p style="color: #999; margin: 0;">No invoices imported for this location yet.</p>';
                }

                // Sort newest first so the most recent upload is at the top
                locImports.sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp));

                let html = '<div style="max-height: 420px; overflow-y: auto;">';
                html += '<table style="width: 100%; border-collapse: collapse; font-size: 0.9em;">';
                html += '<thead><tr style="background:' + headerColor + '; color: white; position: sticky; top: 0;">';
                html += '<th style="padding: 8px 10px; text-align: left; border: 1px solid #ddd; white-space: nowrap;">Import ID</th>';
                html += '<th style="padding: 8px 10px; text-align: left; border: 1px solid #ddd; white-space: nowrap;">Date/Time</th>';
                html += '<th style="padding: 8px 10px; text-align: left; border: 1px solid #ddd;">Filename</th>';
                html += '<th style="padding: 8px 10px; text-align: left; border: 1px solid #ddd; white-space: nowrap;">Delivery Date</th>';
                html += '<th style="padding: 8px 10px; text-align: center; border: 1px solid #ddd;">Products</th>';
                html += '<th style="padding: 8px 10px; text-align: center; border: 1px solid #ddd;">New Items</th>';
                html += '<th style="padding: 8px 10px; text-align: center; border: 1px solid #ddd;">Actions</th>';
                html += '</tr></thead><tbody>';

                locImports.forEach((imp, idx) => {
                    const timestamp = new Date(imp.timestamp).toLocaleString();
                    const rowBg = idx % 2 === 0 ? '#ffffff' : '#f9f9f9';
                    html += '<tr style="background:' + rowBg + '; border-bottom: 1px solid #eee;">';
                    html += '<td style="padding: 8px 10px; border: 1px solid #eee;"><code style="font-size:0.8em;">' + imp.import_id + '</code></td>';
                    html += '<td style="padding: 8px 10px; border: 1px solid #eee; white-space: nowrap;">' + timestamp + '</td>';
                    html += '<td style="padding: 8px 10px; border: 1px solid #eee;">' + imp.filename + '</td>';
                    html += '<td style="padding: 8px 10px; border: 1px solid #eee; white-space: nowrap;"><strong>' + imp.delivery_date + '</strong></td>';
                    html += '<td style="padding: 8px 10px; text-align: center; border: 1px solid #eee;">' + imp.total_products + '</td>';
                    html += '<td style="padding: 8px 10px; text-align: center; border: 1px solid #eee;">';
                    if (imp.new_products_created > 0) {
                        html += '<span style="color: #0056b3; font-weight: bold;">+' + imp.new_products_created + '</span>';
                    } else {
                        html += '<span style="color: #999;">-</span>';
                    }
                    html += '</td>';
                    html += '<td style="padding: 8px 10px; text-align: center; border: 1px solid #eee;">';
                    html += '<button onclick="viewInvoiceDetails(&quot;' + imp.import_id + '&quot;)" style="padding: 4px 10px; background: #4caf50; color: white; border: none; border-radius: 4px; cursor: pointer; margin-right: 4px;">View</button>';
                    html += '<button onclick="deleteInvoiceImport(&quot;' + imp.import_id + '&quot;)" style="padding: 4px 10px; background: #f44336; color: white; border: none; border-radius: 4px; cursor: pointer;">Delete</button>';
                    html += '</td>';
                    html += '</tr>';
                });

                html += '</tbody></table></div>';
                return html;
            }

            // Render Kingsville panel
            const ksvImports = byLocation['Kingsville'] || [];
            document.getElementById('invoiceHistoryKingsville').innerHTML =
                buildLocationTable(ksvImports, '#1565c0');
            document.getElementById('kingsvilleImportCount').textContent =
                ksvImports.length + (ksvImports.length === 1 ? ' import' : ' imports');

            // Render Alice panel
            const aliceImports = byLocation['Alice'] || [];
            document.getElementById('invoiceHistoryAlice').innerHTML =
                buildLocationTable(aliceImports, '#2e7d32');
            document.getElementById('aliceImportCount').textContent =
                aliceImports.length + (aliceImports.length === 1 ? ' import' : ' imports');
        }
        
        function viewInvoiceDetails(importId) {
            fetch('/api/invoices/import/' + importId)
                .then(response => response.json())
                .then(result => {
                    if (result.success) {
                        const imp = result.import;
                        let details = 'Import ID: ' + imp.import_id + '\\n';
                        details += 'Timestamp: ' + new Date(imp.timestamp).toLocaleString() + '\\n';
                        details += 'Filename: ' + imp.filename + '\\n';
                        details += 'Location: ' + imp.location + '\\n';
                        details += 'Delivery Date: ' + imp.delivery_date + '\\n';
                        details += 'Total Products: ' + imp.total_products + '\\n';
                        details += 'Matched: ' + imp.matched_count + '\\n';
                        details += 'New Products Created: ' + imp.new_products_created + '\\n\\n';
                        
                        if (imp.new_product_numbers && imp.new_product_numbers.length > 0) {
                            details += 'New Product Numbers:\\n' + imp.new_product_numbers.join(', ') + '\\n\\n';
                        }
                        
                        details += 'Products in this import:\\n';
                        for (let prodNum in imp.products) {
                            details += prodNum + ': ' + imp.products[prodNum] + ' units\\n';
                        }
                        
                        alert(details);
                    } else {
                        alert('Error: ' + result.message);
                    }
                })
                .catch(error => {
                    console.error('Error fetching details:', error);
                    alert('Error loading import details');
                });
        }
        
        function deleteInvoiceImport(importId) {
            if (!confirm('Are you sure you want to delete this import?\\n\\nThis will remove the quantities from your orders but will NOT delete any new products that were created.\\n\\nImport ID: ' + importId)) {
                return;
            }
            
            fetch('/api/invoices/import/' + importId, {
                method: 'DELETE'
            })
            .then(response => response.json())
            .then(result => {
                if (result.success) {
                    alert(result.message);
                    loadInvoiceHistory();
                } else {
                    alert('Error: ' + result.message);
                }
            })
            .catch(error => {
                console.error('Error deleting import:', error);
                alert('Error deleting import');
            });
        }
        
        // Drag and Drop Functions for Product Reordering
        let draggedRow = null;
        
        function handleDragStart(e) {
            draggedRow = this;
            this.style.opacity = '0.4';
            e.dataTransfer.effectAllowed = 'move';
            e.dataTransfer.setData('text/html', this.innerHTML);
        }
        
        function handleDragOver(e) {
            if (e.preventDefault) {
                e.preventDefault();
            }
            e.dataTransfer.dropEffect = 'move';
            return false;
        }
        
        function handleDrop(e) {
            if (e.stopPropagation) {
                e.stopPropagation();
            }
            
            if (draggedRow !== this) {
                // Get current order
                const tbody = document.getElementById('productManagementTableBody');
                const rows = Array.from(tbody.rows);
                const fromIndex = rows.indexOf(draggedRow);
                const toIndex = rows.indexOf(this);
                
                // Insert dragged row before or after target
                if (fromIndex < toIndex) {
                    this.parentNode.insertBefore(draggedRow, this.nextSibling);
                } else {
                    this.parentNode.insertBefore(draggedRow, this);
                }
                
                // Update row numbers
                updateRowNumbers();
                
                // Save new order to backend
                saveProductOrder();
            }
            
            return false;
        }
        
        function handleDragEnd(e) {
            this.style.opacity = '1';
            
            // Remove drag over styling from all rows
            const rows = document.querySelectorAll('#productManagementTableBody tr');
            rows.forEach(row => {
                row.style.background = '';
            });
        }
        
        function updateRowNumbers() {
            const rows = document.querySelectorAll('#productManagementTableBody tr');
            rows.forEach((row, index) => {
                row.cells[0].innerHTML = '&#128070; ' + (index + 1);
            });
        }
        
        // =====================================================================
        // ANALYTICS TAB — shared state
        // =====================================================================
        let lastMLTrendsData    = null;
        let lastOrderImpactData = null;

        function filterAnalyticsTable(contentId, keyword) {
            var term = keyword.trim().toLowerCase();
            var container = document.getElementById(contentId);
            if (!container) return;

            // Each group block is a <div> wrapping an <h3> header + table.
            // Show/hide individual <tr> rows by matching the first <td> (item name)
            // or the header text (group name).
            var groupDivs = container.querySelectorAll('div[style*="margin-bottom"]');
            groupDivs.forEach(function(groupDiv) {
                var header = groupDiv.querySelector('h3');
                var rows   = groupDiv.querySelectorAll('tbody tr');
                if (!rows.length) return;

                var groupText   = header ? header.textContent.toLowerCase() : '';
                var groupMatch  = term === '' || groupText.indexOf(term) !== -1;
                var visibleRows = 0;

                rows.forEach(function(row) {
                    var rowText = row.textContent.toLowerCase();
                    var show    = term === '' || groupMatch || rowText.indexOf(term) !== -1;
                    row.style.display = show ? '' : 'none';
                    if (show) visibleRows++;
                });

                // Hide the whole group block if nothing in it matches
                groupDiv.style.display = (term === '' || visibleRows > 0 || groupMatch) ? '' : 'none';
            });
        }

        function showAnalyticsSubTab(name) {
            var panels = { trends: 'analyticsTrendsPanel', impact: 'analyticsImpactPanel' };
            Object.keys(panels).forEach(function(k) {
                document.getElementById(panels[k]).style.display = (k === name) ? 'block' : 'none';
                var btn = document.getElementById('analyticsSubTab-' + k);
                if (k === name) {
                    btn.style.background  = '#667eea';
                    btn.style.color       = 'white';
                    btn.style.borderColor = '#667eea';
                } else {
                    btn.style.background  = 'white';
                    btn.style.color       = '#495057';
                    btn.style.borderColor = '#dee2e6';
                }
            });
        }

        // =====================================================================
        // ML TRENDS
        // =====================================================================
        function runMLTrends() {
            var location   = document.getElementById('mlTrendsLocation').value;
            var lookback   = parseInt(document.getElementById('mlTrendsLookback').value, 10) || 90;
            var statusDiv  = document.getElementById('mlTrendsStatus');
            var contentDiv = document.getElementById('mlTrendsContent');
            var exportBtn  = document.getElementById('exportMLTrendsBtn');

            statusDiv.style.display    = 'block';
            statusDiv.style.background = '#d1ecf1';
            statusDiv.style.color      = '#0c5460';
            statusDiv.textContent      = 'Running ML analysis...';
            contentDiv.innerHTML       = '';
            exportBtn.style.display    = 'none';

            fetch('/api/ml/trends', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ location: location, lookback_days: lookback })
            })
            .then(function(r) { return r.json(); })
            .then(function(data) {
                if (!data.success) {
                    statusDiv.style.background = '#f8d7da';
                    statusDiv.style.color      = '#721c24';
                    statusDiv.textContent      = data.message || 'Analysis failed.';
                    return;
                }
                lastMLTrendsData = data;
                renderMLTrends(data);
                var s = data.summary || {};
                statusDiv.style.background = '#d4edda';
                statusDiv.style.color      = '#155724';
                statusDiv.textContent =
                    'Analyzed ' + (s.total_products_analyzed || 0) + ' products — ' +
                    (s.increasing_trend || 0) + ' trending up, ' +
                    (s.decreasing_trend || 0) + ' trending down. ' +
                    'Latest inventory: ' + (s.latest_inventory_date || 'N/A');
                exportBtn.style.display = 'inline-block';
            })
            .catch(function(err) {
                statusDiv.style.background = '#f8d7da';
                statusDiv.style.color      = '#721c24';
                statusDiv.textContent      = 'Error: ' + err.message;
            });
        }

        function renderMLTrends(data) {
            var container = document.getElementById('mlTrendsContent');
            var products  = data.products   || [];
            var priceData = data.price_trends || [];
            var s         = data.summary    || {};

            if (products.length === 0) {
                container.innerHTML = '<div style="padding:20px; color:#6c757d;">No data found for this location / lookback window.</div>';
                return;
            }

            // Summary banner
            var html = '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:12px;margin-bottom:20px;">';
            var banners = [
                { label: 'Analyzed',           val: s.total_products_analyzed || 0, bg: '#e8f4fd', color: '#1976d2' },
                { label: '&#8593; Trending Up',  val: s.increasing_trend || 0,         bg: '#d4edda', color: '#155724' },
                { label: '&#8595; Trending Down', val: s.decreasing_trend || 0,        bg: '#f8d7da', color: '#721c24' },
                { label: 'Stable',             val: s.stable_trend || 0,               bg: '#f8f9fa', color: '#495057' },
                { label: 'Volatile',           val: s.volatile_products || 0,          bg: '#fff3cd', color: '#856404' },
                { label: 'High Confidence',    val: s.high_confidence_trends || 0,     bg: '#d1ecf1', color: '#0c5460' },
            ];
            banners.forEach(function(b) {
                html += '<div style="background:' + b.bg + ';border-radius:10px;padding:14px;text-align:center;">';
                html += '<div style="font-size:1.6em;font-weight:700;color:' + b.color + ';">' + b.val + '</div>';
                html += '<div style="font-size:0.8em;color:' + b.color + ';">' + b.label + '</div>';
                html += '</div>';
            });
            html += '</div>';

            // Group products by category
            var groups = {};
            products.forEach(function(p) {
                var g = p.group || 'Uncategorized';
                if (!groups[g]) groups[g] = [];
                groups[g].push(p);
            });

            Object.keys(groups).sort().forEach(function(group) {
                html += '<div style="margin-bottom:20px;">';
                html += '<h3 style="background:#667eea;color:white;padding:10px 14px;border-radius:8px 8px 0 0;margin:0;">' + escapeHtml(group) + '</h3>';
                html += '<div class="report-table-shell"><table class="report-table" style="--report-header-bg:#eef2ff; --report-header-color:#1f2937;">';
                html += '<thead><tr style="font-size:0.85em;">';
                ['Description','Trend','Confidence','Mean Order Qty','Predicted Next','Current Stock','Busiest Day','Volatility','Data Pts'].forEach(function(h) {
                    html += '<th style="padding:8px;border:1px solid #dee2e6;white-space:nowrap;">' + h + '</th>';
                });
                html += '</tr></thead><tbody>';

                groups[group].forEach(function(p) {
                    var trendBg   = p.trend === 'increasing' ? '#d4edda' : p.trend === 'decreasing' ? '#f8d7da' : '#f8f9fa';
                    var trendIcon = p.trend === 'increasing' ? '&#8593;' : p.trend === 'decreasing' ? '&#8595;' : '&#8594;';
                    var confColor = p.confidence === 'high' ? '#155724' : p.confidence === 'medium' ? '#856404' : '#6c757d';
                    var volColor  = p.volatility === 'volatile' ? '#721c24' : p.volatility === 'moderate' ? '#856404' : '#155724';

                    html += '<tr>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;">' + escapeHtml(p.description) + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;background:' + trendBg + ';text-align:center;font-weight:600;">' + trendIcon + ' ' + p.trend + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;color:' + confColor + ';font-weight:600;">' + p.confidence + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">' + p.mean_order_qty + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;font-weight:600;">' + p.predicted_next_order + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">' + p.current_stock + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">' + (p.busiest_day || '&mdash;') + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;color:' + volColor + ';">' + p.volatility + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">' + p.data_points + '</td>';
                    html += '</tr>';
                });
                html += '</tbody></table></div></div>';
            });

            // Price trends section
            if (priceData.length > 0) {
                html += '<div style="margin-top:24px;">';
                html += '<h3 style="background:#ef6c00;color:white;padding:10px 14px;border-radius:8px 8px 0 0;margin:0;">Price Drift (Cost Trends)</h3>';
                html += '<div class="report-table-shell"><table class="report-table" style="--report-header-bg:#fff3e0; --report-header-color:#7c2d12;">';
                html += '<thead><tr style="font-size:0.85em;">';
                ['Description','Group','First Price','Latest Price','% Change','Trend','$/wk','Observations'].forEach(function(h) {
                    html += '<th style="padding:8px;border:1px solid #dee2e6;">' + h + '</th>';
                });
                html += '</tr></thead><tbody>';
                priceData.forEach(function(p) {
                    var bg   = p.trend === 'rising' ? '#fff3cd' : p.trend === 'falling' ? '#d4edda' : '#f8f9fa';
                    var icon = p.trend === 'rising' ? '&#8593;' : p.trend === 'falling' ? '&#8595;' : '&#8594;';
                    html += '<tr style="background:' + bg + ';">';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;">'     + escapeHtml(p.description) + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;">'     + escapeHtml(p.group) + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">$' + p.first_price + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;font-weight:600;">$' + p.latest_price + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;font-weight:700;">' + p.pct_change + '%</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">' + icon + ' ' + p.trend + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">$' + p.slope_per_week.toFixed(3) + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">' + p.observations + '</td>';
                    html += '</tr>';
                });
                html += '</tbody></table></div></div>';
            }

            container.innerHTML = html;
            document.getElementById('mlTrendsSearchBar').style.display = 'block';
            document.getElementById('mlTrendsSearch').value = '';
        }

        function exportMLTrendsCSV() {
            if (!lastMLTrendsData || !lastMLTrendsData.products) return;
            var csv = 'Group,Description,Trend,Confidence,Mean Order Qty,Predicted Next Order,Current Stock,Busiest Day,Volatility,Data Points,R2\\n';
            lastMLTrendsData.products.forEach(function(p) {
                csv += '"' + String(p.group        ||'').replace(/"/g,'""') + '",';
                csv += '"' + String(p.description  ||'').replace(/"/g,'""') + '",';
                csv += '"' + (p.trend       ||'') + '",';
                csv += '"' + (p.confidence  ||'') + '",';
                csv += (p.mean_order_qty   ||0) + ',';
                csv += (p.predicted_next_order||0) + ',';
                csv += (p.current_stock    ||0) + ',';
                csv += '"' + (p.busiest_day||'') + '",';
                csv += '"' + (p.volatility ||'') + '",';
                csv += (p.data_points||0) + ',';
                csv += (p.r2||0) + '\\n';
            });
            var blob = new Blob([csv], { type: 'text/csv' });
            var url  = window.URL.createObjectURL(blob);
            var a = document.createElement('a');
            a.href = url; a.download = 'ml_trends.csv';
            document.body.appendChild(a); a.click();
            document.body.removeChild(a); window.URL.revokeObjectURL(url);
        }

        // =====================================================================
        // ORDER IMPACT
        // =====================================================================
        function runOrderImpact() {
            var location      = document.getElementById('impactLocation').value;
            var lookback      = parseInt(document.getElementById('impactLookback').value, 10) || 90;
            var daysToCount   = parseInt(document.getElementById('impactDaysToCount').value, 10) || 7;
            var statusDiv     = document.getElementById('impactStatus');
            var contentDiv    = document.getElementById('impactContent');
            var exportBtn     = document.getElementById('exportOrderImpactBtn');

            statusDiv.style.display    = 'block';
            statusDiv.style.background = '#d1ecf1';
            statusDiv.style.color      = '#0c5460';
            statusDiv.textContent      = 'Analyzing order impact...';
            contentDiv.innerHTML       = '';
            exportBtn.style.display    = 'none';

            fetch('/api/ml/order-impact', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ location: location, lookback_days: lookback, days_to_next_count: daysToCount })
            })
            .then(function(r) { return r.json(); })
            .then(function(data) {
                if (!data.success) {
                    statusDiv.style.background = '#f8d7da';
                    statusDiv.style.color      = '#721c24';
                    statusDiv.textContent      = data.message || 'Analysis failed.';
                    return;
                }
                lastOrderImpactData = data;
                renderOrderImpact(data);
                var s = data.summary || {};
                statusDiv.style.background = '#d4edda';
                statusDiv.style.color      = '#155724';
                statusDiv.textContent =
                    (s.total_products || 0) + ' products analyzed across ' +
                    (s.periods_analyzed || 0) + ' inventory periods. ' +
                    (s.products_run_out || 0) + ' will run out before next count. ' +
                    (s.products_at_risk || 0) + ' low stock.';
                exportBtn.style.display = 'inline-block';
            })
            .catch(function(err) {
                statusDiv.style.background = '#f8d7da';
                statusDiv.style.color      = '#721c24';
                statusDiv.textContent      = 'Error: ' + err.message;
            });
        }

        function renderOrderImpact(data) {
            var container   = document.getElementById('impactContent');
            var products    = data.products || [];
            var daysToCount = data.days_to_next_count || 7;
            var s           = data.summary || {};

            if (products.length === 0) {
                container.innerHTML = '<div style="padding:20px;color:#6c757d;">' +
                    (s.message || 'No data found. Make sure you have both inventory snapshots and orders uploaded.') + '</div>';
                return;
            }

            // Summary banner
            var html = '<div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:20px;">';
            var banners = [
                { label: 'Products Tracked',   val: s.total_products    || 0,            bg: '#e8f4fd', color: '#1976d2' },
                { label: '&#128308; Will Run Out', val: s.products_run_out || 0,          bg: '#f8d7da', color: '#721c24' },
                { label: '&#128993; Low Stock',    val: s.products_at_risk || 0,          bg: '#fff3cd', color: '#856404' },
                { label: 'Periods Analyzed',   val: s.periods_analyzed  || 0,            bg: '#f8f9fa', color: '#495057' },
                { label: 'Latest Count',       val: s.latest_inventory_date || '&mdash;', bg: '#d4edda', color: '#155724' },
            ];
            banners.forEach(function(b) {
                html += '<div style="background:' + b.bg + ';border-radius:10px;padding:14px;text-align:center;">';
                html += '<div style="font-size:1.4em;font-weight:700;color:' + b.color + ';">' + b.val + '</div>';
                html += '<div style="font-size:0.8em;color:' + b.color + ';">' + b.label + '</div></div>';
            });
            html += '</div>';

            // Color-coding legend
            html += '<div style="display:flex;gap:12px;flex-wrap:wrap;margin-bottom:16px;font-size:0.85em;">';
            html += '<span style="background:#d4edda;padding:4px 10px;border-radius:4px;">&#128994; Plenty of stock</span>';
            html += '<span style="background:#fff3cd;padding:4px 10px;border-radius:4px;">&#128993; Getting low (3&ndash;' + (daysToCount + 3) + ' days)</span>';
            html += '<span style="background:#f8d7da;padding:4px 10px;border-radius:4px;">&#128308; Runs out before count (&lt;3 days or negative)</span>';
            html += '<span style="background:#e8f4fd;padding:4px 10px;border-radius:4px;">&#129001; No usage data yet</span>';
            html += '</div>';

            // Group products by category
            var groups = {};
            products.forEach(function(p) {
                var g = p.group || 'Uncategorized';
                if (!groups[g]) groups[g] = [];
                groups[g].push(p);
            });

            Object.keys(groups).sort().forEach(function(group) {
                html += '<div style="margin-bottom:24px;">';
                html += '<h3 style="background:#ff8f00;color:white;padding:10px 14px;border-radius:8px 8px 0 0;margin:0;">' + escapeHtml(group) + '</h3>';
                html += '<div class="report-table-shell"><table class="report-table" style="--report-header-bg:#fff8e1; --report-header-color:#7c2d12;">';
                html += '<thead><tr style="font-size:0.82em;">';
                [
                    'Item',
                    'Current On-Hand',
                    'Avg Cases / Order',
                    'Avg Daily Use',
                    'Pred. Next Order',
                    'Est. On-Hand After Order',
                    'Est. Remaining at Count',
                    'Days Until Empty',
                    'Periods'
                ].forEach(function(h) {
                    html += '<th style="padding:8px;border:1px solid #dee2e6;white-space:nowrap;">' + h + '</th>';
                });
                html += '</tr></thead><tbody>';

                groups[group].forEach(function(p) {
                    var rowBg = '#ffffff';
                    var rem  = p.projected_remaining_at_count;
                    var rate = p.avg_daily_rate || 0;
                    if (rem === null || rem === undefined) {
                        rowBg = '#e8f4fd';   // no usage data
                    } else if (rem <= 0 || (rate > 0 && rem < rate * 3)) {
                        rowBg = '#f8d7da';   // runs out / critical
                    } else if (rate > 0 && rem < rate * (daysToCount + 4)) {
                        rowBg = '#fff3cd';   // getting low
                    } else {
                        rowBg = '#d4edda';   // healthy
                    }

                    var remDisplay  = (rem === null || rem === undefined) ? 'N/A'
                        : (rem < 0
                            ? '<span style="color:#721c24;font-weight:700;">&#9888; ' + rem + '</span>'
                            : String(rem));
                    var burnDisplay = (p.burn_down_days === null || p.burn_down_days === undefined)
                        ? 'N/A' : p.burn_down_days + 'd';
                    var dailyDisplay = rate > 0 ? rate.toFixed(2) : 'N/A';

                    html += '<tr style="background:' + rowBg + ';">';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;font-weight:500;">'    + escapeHtml(p.description) + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">'  + p.current_stock + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">'  + p.avg_order_qty + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">'  + dailyDisplay + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;font-weight:600;">' + p.predicted_next_order + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">'  + (p.projected_on_hand_after_order !== null && p.projected_on_hand_after_order !== undefined ? p.projected_on_hand_after_order : 'N/A') + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;font-weight:700;">' + remDisplay + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;">'  + burnDisplay + '</td>';
                    html += '<td style="padding:8px;border:1px solid #dee2e6;text-align:center;color:#6c757d;">' + p.periods_analyzed + '</td>';
                    html += '</tr>';
                });
                html += '</tbody></table></div></div>';
            });

            container.innerHTML = html;
            document.getElementById('impactSearchBar').style.display = 'block';
            document.getElementById('impactSearch').value = '';
        }

        function exportOrderImpactCSV() {
            if (!lastOrderImpactData || !lastOrderImpactData.products) return;
            var csv = 'Group,Description,Current Stock,Avg Cases/Order,Avg Daily Use,Predicted Next Order,' +
                      'Est On-Hand After Order,Est Remaining at Count,Days Until Empty,Periods Analyzed\\n';
            lastOrderImpactData.products.forEach(function(p) {
                csv += '"' + String(p.group        ||'').replace(/"/g,'""') + '",';
                csv += '"' + String(p.description  ||'').replace(/"/g,'""') + '",';
                csv += (p.current_stock    ||0) + ',';
                csv += (p.avg_order_qty    ||0) + ',';
                csv += (p.avg_daily_rate   ||0) + ',';
                csv += (p.predicted_next_order||0) + ',';
                csv += (p.projected_on_hand_after_order !== null && p.projected_on_hand_after_order !== undefined ? p.projected_on_hand_after_order : '') + ',';
                csv += (p.projected_remaining_at_count  !== null && p.projected_remaining_at_count  !== undefined ? p.projected_remaining_at_count  : '') + ',';
                csv += (p.burn_down_days !== null && p.burn_down_days !== undefined ? p.burn_down_days : '') + ',';
                csv += (p.periods_analyzed||0) + '\\n';
            });
            var blob = new Blob([csv], { type: 'text/csv' });
            var url  = window.URL.createObjectURL(blob);
            var a = document.createElement('a');
            a.href = url; a.download = 'order_impact.csv';
            document.body.appendChild(a); a.click();
            document.body.removeChild(a); window.URL.revokeObjectURL(url);
        }

        function saveProductOrder() {
            const tbody = document.getElementById('productManagementTableBody');
            const rows = Array.from(tbody.rows);
            const productNumbers = rows.map(row => row.dataset.productNumber);
            
            fetch('/api/products/reorder', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ product_order: productNumbers })
            })
            .then(response => response.json())
            .then(result => {
                if (result.success) {
                    console.log('Product order saved successfully');
                    // Reload products to update all views
                    loadProducts();
                } else {
                    alert('Error saving order: ' + result.message);
                }
            })
            .catch(error => {
                console.error('Error saving product order:', error);
                alert('Error saving order');
            });
        }
    </script>
</body>
</html>
'''

if __name__ == '__main__':
    # Load data on startup
    print("\n" + "="*60)
    print("[*] Inventory Control 3 - Loading Data...")
    print("="*60)
    
    load_products()
    load_inventory_database()
    load_orders_database()
    load_invoice_import_log()
    load_order_price_log()
    
    # Display what was loaded
    print(f"\n[*] Data Summary:")
    print(f"  - Products: {len(products_list)}")
    print(f"  - Locations with orders: {len(order_data)}")
    total_orders = sum(len(dates) for dates in order_data.values())
    print(f"  - Total order dates: {total_orders}")
    print(f"  - Invoice imports: {len(invoice_import_log)}")
    print(f"  - Order price logs: {len(order_price_log)}")
    
    print("\n" + "="*60)
    print("[*] Inventory Control 3 - Web Version")
    print("="*60)
    print("\nServer starting...")
    print("Access the application at: http://localhost:5003")
    print("Or from another device: http://YOUR_IP:5003")
    print("\nPress CTRL+C to stop the server")
    print("="*60 + "\n")
    
    # extra_files: only watch .py files inside the project folder itself.
    # This stops Flask's reloader from scanning the entire venv (scipy/sklearn
    # have thousands of files that trigger endless restarts after a fresh install).
    import glob
    project_dir = os.path.dirname(os.path.abspath(__file__))
    watch_files = glob.glob(os.path.join(project_dir, '*.py'))

    app.run(
        debug=True,
        host='0.0.0.0',
        port=5003,
        extra_files=watch_files,    # only watch project .py files
        use_reloader=True,
        reloader_type='stat',       # 'stat' polls files instead of using watchdog;
                                    # avoids the venv-scanning loop that watchdog causes
    )
