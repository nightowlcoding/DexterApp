"""
ml_trends.py
============
Machine learning trend analysis module for Inventory Control 2.

This module reads the existing orders_database.json and inventory_database.json
data and runs lightweight linear regression models on each product to answer:

  - Is demand for this product going UP, DOWN, or STABLE?
  - Which day of the week does this product sell the most?
  - How predictable (volatile) is the ordering pattern?
  - What is the predicted order quantity for next week?
  - Are ingredient prices creeping up over time?

No external dependencies required — uses pure Python math.
"""

import math
from datetime import datetime, timedelta

ML_AVAILABLE = True  # always available — no external libraries required


# ---------------------------------------------------------------------------
# Pure-Python linear regression helpers (replaces sklearn + numpy)
# ---------------------------------------------------------------------------

def _linreg(x_list, y_list):
    """Ordinary least squares. Returns (slope, intercept)."""
    n = len(x_list)
    if n < 2:
        return 0.0, (y_list[0] if y_list else 0.0)
    sx = sum(x_list)
    sy = sum(y_list)
    sxy = sum(x * y for x, y in zip(x_list, y_list))
    sxx = sum(x * x for x in x_list)
    denom = n * sxx - sx * sx
    if denom == 0:
        return 0.0, sy / n
    slope = (n * sxy - sx * sy) / denom
    intercept = (sy - slope * sx) / n
    return slope, intercept


def _predict(slope, intercept, x_val):
    return slope * x_val + intercept


def _r2(y_list, y_pred_list):
    """R² coefficient of determination."""
    mean_y = sum(y_list) / len(y_list)
    ss_tot = sum((y - mean_y) ** 2 for y in y_list)
    ss_res = sum((y - yp) ** 2 for y, yp in zip(y_list, y_pred_list))
    if ss_tot == 0:
        return 1.0 if ss_res == 0 else 0.0
    return max(0.0, 1.0 - ss_res / ss_tot)


def _mean(lst):
    return sum(lst) / len(lst) if lst else 0.0


def _std(lst):
    if len(lst) < 2:
        return 0.0
    m = _mean(lst)
    return math.sqrt(sum((x - m) ** 2 for x in lst) / len(lst))


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _parse_date(s):
    """Convert a 'YYYY-MM-DD' string to a date object, or return None on failure."""
    try:
        return datetime.strptime(s, '%Y-%m-%d').date()
    except Exception:
        return None


def _normalize_product_number(value):
    text = str(value or '').strip()
    if not text or text.upper() == 'NAN':
        return ''
    if text.endswith('.0'):
        try:
            return str(int(float(text)))
        except Exception:
            return text
    return text


def _normalize_group_name(value):
    return str(value or '').strip()


def _is_unassigned_product(product):
    return _normalize_group_name(product.get('Group Name', '')).upper() == 'UNASSIGNED'


def _is_assigned_sub_product(product):
    return _normalize_group_name(product.get('Group Name', '')).upper() == 'ASSIGNED SUB'


def _build_product_mix_rollup_maps(products_list):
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

        parent_num = _normalize_product_number(product.get('Sub Parent Product Number', ''))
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


# ---------------------------------------------------------------------------
# Main public function
# ---------------------------------------------------------------------------

def analyze_product_trends(order_data, inventory_data, products_list,
                            location, lookback_days=90, order_price_log=None):
    """
    Entry point called by the /api/ml/trends Flask route.

    Parameters
    ----------
    order_data       : dict  — the global order_data dict from app.py
                               structure: {location: {date_str: {product_num: qty}}}
    inventory_data   : dict  — the global inventory_data dict from app.py
                               structure: {location: {date_str: {product_num: qty}}}
    products_list    : list  — the global products_list from app.py (each product is a dict)
    location         : str   — which restaurant location to analyze (e.g. 'Kingsville')
    lookback_days    : int   — how many days of history to use (default 90)
    order_price_log  : list  — optional price-per-order entries for cost drift analysis

    Returns
    -------
    dict with keys:
      ml_available  — bool, False if scikit-learn is not installed
      products      — list of per-product trend records
      price_trends  — list of per-product cost drift records
      summary       — aggregate counts (how many trending up/down/stable, etc.)
    """

    if not ML_AVAILABLE:  # pragma: no cover — always True
        return {
            'ml_available': False,
            'message': 'ML analysis unavailable.',
            'products': [],
            'price_trends': [],
            'summary': {}
        }

    today = datetime.now().date()
    start_date = today - timedelta(days=lookback_days)

    # Human-readable weekday names indexed by Python's weekday() (0=Monday … 6=Sunday)
    DOW_NAMES = ['Monday', 'Tuesday', 'Wednesday', 'Thursday',
                 'Friday', 'Saturday', 'Sunday']
    rollup_state = _build_product_mix_rollup_maps(products_list)
    product_lookup = rollup_state['product_lookup']
    child_to_parent = rollup_state['child_to_parent']
    member_numbers_by_display = rollup_state['member_numbers_by_display']

    # -----------------------------------------------------------------------
    # Step 1 — Build a time series (list of date, qty pairs) for each product
    # that has at least one order in the lookback window for this location.
    # -----------------------------------------------------------------------
    product_series = {}
    for date_str, product_map in (order_data.get(location) or {}).items():
        d = _parse_date(date_str)
        if d is None or d < start_date:
            continue  # skip dates outside our window

        for prod_num, qty in product_map.items():
            normalized_num = _normalize_product_number(prod_num)
            if not normalized_num:
                continue
            display_num = child_to_parent.get(normalized_num, normalized_num)
            try:
                qty_val = float(qty)
            except (ValueError, TypeError):
                qty_val = 0.0

            # Only record non-zero orders — a 0 means "not ordered that day"
            # and would distort the trend line
            if qty_val > 0:
                product_series.setdefault(display_num, []).append((d, qty_val))

    # -----------------------------------------------------------------------
    # Step 2 — Build a quick lookup dict so we can get product name/brand/group
    # by product number without searching the full list every time.
    # -----------------------------------------------------------------------
    product_info = {
        _normalize_product_number(product.get('Product Number', '')): product
        for product in rollup_state['display_products']
        if _normalize_product_number(product.get('Product Number', ''))
    }

    # -----------------------------------------------------------------------
    # Step 3 — Find the most recent inventory snapshot for this location.
    # We use this to show "current stock on hand" next to the trend.
    # -----------------------------------------------------------------------
    latest_inv_date = None
    latest_inv = {}
    for inv_date_str, snap in (inventory_data.get(location) or {}).items():
        d = _parse_date(inv_date_str)
        if d is not None and (latest_inv_date is None or d > latest_inv_date):
            latest_inv_date = d
            latest_inv = snap  # most recent snapshot wins

    # -----------------------------------------------------------------------
    # Step 4 — For each product that has order history, fit a linear regression
    # line through its order quantities and extract trend signals.
    # -----------------------------------------------------------------------
    product_results = []

    for prod_num, events in product_series.items():
        # Sort chronologically so the regression line goes left-to-right
        events.sort(key=lambda x: x[0])
        dates, quantities = zip(*events)
        n = len(quantities)

        # Convert calendar dates to integer offsets from the first order date.
        # Linear regression needs numbers, not date objects.
        origin = dates[0].toordinal()
        x_vals = [(d.toordinal() - origin) for d in dates]
        y_vals = list(quantities)

        # Fit the line: y = slope * x + intercept
        slope, intercept = _linreg(x_vals, y_vals)
        slope_per_week = round(slope * 7, 4)    # convert to units per week (easier to read)

        # R² score = 0.0 (random scatter) to 1.0 (perfect straight line).
        # We use this to decide how trustworthy the trend direction is.
        y_pred = [_predict(slope, intercept, x) for x in x_vals]
        r2 = round(_r2(y_vals, y_pred), 3) if n >= 2 else 0.0

        # ---- Trend direction ----
        # Only call it "increasing" or "decreasing" if:
        #   a) the R² is decent (≥0.20) meaning the line actually fits the data, AND
        #   b) the slope is bigger than 3% of the mean (avoids false positives on tiny moves)
        mean_qty = _mean(y_vals)
        significance = max(0.05, mean_qty * 0.03)
        if r2 >= 0.20 and abs(slope_per_week) > significance:
            trend = 'increasing' if slope_per_week > 0 else 'decreasing'
        else:
            trend = 'stable'

        # ---- Predict next order ----
        # Project the regression line 7 days past today to get a next-order estimate.
        days_ahead = (today - dates[0]).days + 7
        predicted_next = round(max(0.0, _predict(slope, intercept, days_ahead)), 2)

        # ---- Day-of-week (DOW) breakdown ----
        # Average order quantity grouped by day of the week.
        # e.g. "Thursday avg = 14 cases, Tuesday avg = 10 cases"
        dow_totals, dow_counts = {}, {}
        for d, q in zip(dates, quantities):
            dow = d.weekday()
            dow_totals[dow] = dow_totals.get(dow, 0.0) + q
            dow_counts[dow] = dow_counts.get(dow, 0) + 1
        dow_averages = {
            DOW_NAMES[k]: round(dow_totals[k] / dow_counts[k], 2)
            for k in dow_totals
        }
        busiest_day = max(dow_averages, key=dow_averages.get) if dow_averages else None

        # ---- Volatility (how erratic the ordering is) ----
        # Coefficient of Variation = std_dev / mean. Higher = more unpredictable.
        cv = _std(y_vals) / mean_qty if mean_qty > 0 else 0.0
        if cv < 0.15:
            volatility = 'stable'       # very consistent ordering
        elif cv < 0.35:
            volatility = 'moderate'     # some variation week to week
        else:
            volatility = 'volatile'     # large swings — watch this product

        # ---- Confidence in the trend label ----
        # More data points + better R² = higher confidence
        if n >= 8 and r2 >= 0.5:
            confidence = 'high'
        elif n >= 4 and r2 >= 0.25:
            confidence = 'medium'
        else:
            confidence = 'low'

        # Pull product metadata from the lookup dict
        info = product_info.get(prod_num, product_lookup.get(prod_num, {}))
        member_numbers = member_numbers_by_display.get(prod_num, [prod_num])
        current_stock = sum(float(latest_inv.get(member_num, 0) or 0) for member_num in member_numbers)

        product_results.append({
            'product_number': prod_num,
            'description': info.get('Product Description', ''),
            'brand': info.get('Product Brand', ''),
            'group': info.get('Group Name', ''),
            'member_product_numbers': member_numbers,
            'rolled_up_sub_count': max(0, len(member_numbers) - 1),
            'data_points': n,                           # how many order events were used
            'mean_order_qty': round(mean_qty, 2),       # average quantity ordered
            'trend': trend,                             # 'increasing' | 'decreasing' | 'stable'
            'slope_per_week': slope_per_week,           # change in qty per week (+up, -down)
            'r2': r2,                                   # fit quality 0–1
            'confidence': confidence,                   # 'high' | 'medium' | 'low'
            'predicted_next_order': predicted_next,     # ML-projected next order qty
            'current_stock': round(current_stock, 2),
            'volatility': volatility,                   # 'stable' | 'moderate' | 'volatile'
            'cv': round(cv, 3),                         # raw coefficient of variation
            'dow_averages': dow_averages,               # avg qty by weekday name
            'busiest_day': busiest_day,                 # weekday with highest avg demand
            'date_range': {
                'first': dates[0].isoformat(),
                'last': dates[-1].isoformat()
            }
        })

    # Sort: products with the most data points first (most reliable), then alphabetically
    product_results.sort(key=lambda x: (-x['data_points'], x['description']))

    # -----------------------------------------------------------------------
    # Step 5 — Analyze price trends from the order price log
    # -----------------------------------------------------------------------
    price_trends = _analyze_price_trends(
        order_price_log or [], location, lookback_days, product_info
    )

    # -----------------------------------------------------------------------
    # Step 6 — Build a summary so the UI can show high-level numbers
    # -----------------------------------------------------------------------
    increasing = sum(1 for p in product_results if p['trend'] == 'increasing')
    decreasing = sum(1 for p in product_results if p['trend'] == 'decreasing')

    summary = {
        'total_products_analyzed': len(product_results),
        'increasing_trend': increasing,
        'decreasing_trend': decreasing,
        'stable_trend': len(product_results) - increasing - decreasing,
        'volatile_products': sum(1 for p in product_results if p['volatility'] == 'volatile'),
        'high_confidence_trends': sum(1 for p in product_results if p['confidence'] == 'high'),
        'lookback_days': lookback_days,
        'location': location,
        'latest_inventory_date': latest_inv_date.isoformat() if latest_inv_date else None
    }

    return {
        'ml_available': True,
        'products': product_results,
        'price_trends': price_trends,
        'summary': summary
    }


# ---------------------------------------------------------------------------
# Price trend helper
# ---------------------------------------------------------------------------

def _analyze_price_trends(order_price_log, location, lookback_days, product_info):
    """
    Separate function that reads the price log (prices captured from uploaded
    order CSVs) and fits a linear regression per product to detect cost creep.

    For example: "Chicken Wings were $142/case in January, now $155/case in March
    — that's +8.8% and rising at $0.50/week."

    Returns a list sorted by absolute % change (biggest price movers first).
    """
    if not ML_AVAILABLE:  # pragma: no cover
        return []

    today = datetime.now().date()
    start_date = today - timedelta(days=lookback_days)

    # Group price observations by product number
    price_series = {}
    for entry in order_price_log:
        # Only look at entries that match the requested location
        if entry.get('location') != location:
            continue

        d = _parse_date(entry.get('order_date', ''))
        if d is None or d < start_date:
            continue

        for prod_num, price in entry.get('product_prices', {}).items():
            try:
                pv = float(price)
            except (ValueError, TypeError):
                continue
            if pv > 0:
                price_series.setdefault(str(prod_num), []).append((d, pv))

    results = []
    for prod_num, obs in price_series.items():
        # Need at least 2 price points to draw a trend line
        if len(obs) < 2:
            continue

        obs.sort(key=lambda x: x[0])
        dates, prices = zip(*obs)

        origin = dates[0].toordinal()
        x_vals = [(d.toordinal() - origin) for d in dates]
        y_vals = list(prices)

        slope, _intercept = _linreg(x_vals, y_vals)
        slope_per_week = slope * 7  # price change per week in dollars

        first_p = float(y_vals[0])
        last_p = float(y_vals[-1])
        # % change from first observed price to most recent observed price
        pct_change = ((last_p - first_p) / first_p * 100) if first_p > 0 else 0.0

        # Label the trend direction
        if slope_per_week > 0.001:
            price_trend = 'rising'
        elif slope_per_week < -0.001:
            price_trend = 'falling'
        else:
            price_trend = 'stable'

        info = product_info.get(prod_num, {})
        results.append({
            'product_number': prod_num,
            'description': info.get('Product Description', ''),
            'group': info.get('Group Name', ''),
            'observations': len(obs),               # how many price data points
            'first_price': round(first_p, 4),       # earliest price in window
            'latest_price': round(last_p, 4),       # most recent price in window
            'pct_change': round(pct_change, 2),     # % change first → last
            'slope_per_week': round(slope_per_week, 4),  # $/week trend
            'trend': price_trend,                   # 'rising' | 'falling' | 'stable'
            'date_range': {
                'first': dates[0].isoformat(),
                'last': dates[-1].isoformat()
            }
        })

    # Sort by biggest absolute price move first so the most important items surface first
    results.sort(key=lambda x: abs(x['pct_change']), reverse=True)
    return results


# ---------------------------------------------------------------------------
# Order Impact Analysis
# ---------------------------------------------------------------------------

def analyze_order_impact(order_data, inventory_data, products_list,
                         location, lookback_days=90, days_to_next_count=7):
    """
    Pair consecutive inventory snapshots with orders that arrived between them
    to compute per-product consumption rates and forward stock projections.

    For each (prev_snapshot, curr_snapshot) pair:
        consumed    = prev_inv + orders_in_window - curr_inv   (clamped >= 0)
        daily_rate  = consumed / days_between_snapshots

    Then projects:
        projected_on_hand_after_order = current_stock + predicted_next_order
        projected_remaining_at_count  = projected_on_hand_after - (daily_rate * days_to_next_count)

    Work week runs Sunday-Saturday. days_to_next_count should reflect days
    until the next Sunday count (e.g. if ordering Wednesday, enter 4).

    Parameters
    ----------
    order_data          : dict  -- {location: {date_str: {product_num: qty}}}
    inventory_data      : dict  -- {location: {date_str: {product_num: qty}}}
    products_list       : list  -- product catalog dicts
    location            : str
    lookback_days       : int   -- how far back to look (default 90)
    days_to_next_count  : int   -- days until next inventory count (default 7)
    """
    today = datetime.now().date()
    start_date = today - timedelta(days=lookback_days)
    rollup_state = _build_product_mix_rollup_maps(products_list)
    product_lookup = rollup_state['product_lookup']
    child_to_parent = rollup_state['child_to_parent']
    member_numbers_by_display = rollup_state['member_numbers_by_display']

    # Product metadata lookup
    product_info = {
        _normalize_product_number(product.get('Product Number', '')): product
        for product in rollup_state['display_products']
        if _normalize_product_number(product.get('Product Number', ''))
    }

    # All inventory snapshot dates for this location, sorted ascending
    loc_inv = inventory_data.get(location) or {}
    inv_dates = sorted(
        d for d in (_parse_date(ds) for ds in loc_inv.keys()) if d is not None
    )

    if len(inv_dates) < 2:
        return {
            'success': True,
            'products': [],
            'summary': {
                'message': 'Need at least 2 inventory snapshots to compute consumption.',
                'total_products': 0,
                'products_at_risk': 0,
                'products_run_out': 0,
                'periods_analyzed': 0,
            },
            'location': location,
            'lookback_days': lookback_days,
            'days_to_next_count': days_to_next_count,
        }

    # Keep dates >= start_date but include one earlier snapshot so the first
    # period has a valid starting inventory baseline.
    in_window = [d for d in inv_dates if d >= start_date]
    earlier   = [d for d in inv_dates if d < start_date]
    if earlier:
        in_window = [earlier[-1]] + in_window

    if len(in_window) < 2:
        return {
            'success': True,
            'products': [],
            'summary': {
                'message': 'Not enough inventory snapshots in the selected date range.',
                'total_products': 0,
                'products_at_risk': 0,
                'products_run_out': 0,
                'periods_analyzed': 0,
            },
            'location': location,
            'lookback_days': lookback_days,
            'days_to_next_count': days_to_next_count,
        }

    # Build all order events: product_num -> [(date, qty)]
    loc_orders = order_data.get(location) or {}
    all_order_events = {}
    for date_str, product_map in loc_orders.items():
        d = _parse_date(date_str)
        if d is None:
            continue
        for prod_num, qty in product_map.items():
            normalized_num = _normalize_product_number(prod_num)
            if not normalized_num:
                continue
            display_num = child_to_parent.get(normalized_num, normalized_num)
            try:
                qty_val = float(qty)
            except (ValueError, TypeError):
                qty_val = 0.0
            if qty_val > 0:
                all_order_events.setdefault(display_num, []).append((d, qty_val))

    # For each consecutive snapshot pair, compute per-product consumption
    product_periods = {}   # product_num -> list of period dicts

    for i in range(len(in_window) - 1):
        prev_date = in_window[i]
        curr_date = in_window[i + 1]
        days_in_period = (curr_date - prev_date).days
        if days_in_period <= 0:
            continue

        prev_snap = loc_inv.get(prev_date.isoformat(), {})
        curr_snap = loc_inv.get(curr_date.isoformat(), {})

        # Sum orders that arrived in (prev_date, curr_date]
        period_orders = {}
        for prod_num, events in all_order_events.items():
            total = sum(q for d, q in events if prev_date < d <= curr_date)
            if total > 0:
                period_orders[prod_num] = total

        for prod_num, order_qty in period_orders.items():
            member_numbers = member_numbers_by_display.get(prod_num, [prod_num])
            prev_stock = sum(float(prev_snap.get(member_num, 0) or 0) for member_num in member_numbers)
            curr_stock = sum(float(curr_snap.get(member_num, 0) or 0) for member_num in member_numbers)

            # consumed = beginning + received - ending (clamped for counting noise)
            consumed   = max(0.0, prev_stock + order_qty - curr_stock)
            daily_rate = consumed / days_in_period

            product_periods.setdefault(prod_num, []).append({
                'period_start': prev_date.isoformat(),
                'period_end':   curr_date.isoformat(),
                'days':         days_in_period,
                'prev_inv':     round(prev_stock, 2),
                'order_qty':    round(order_qty, 2),
                'curr_inv':     round(curr_stock, 2),
                'consumed':     round(consumed, 2),
                'daily_rate':   round(daily_rate, 4),
            })

    # Latest snapshot (last date in our window)
    latest_inv_date = in_window[-1]
    latest_inv      = loc_inv.get(latest_inv_date.isoformat(), {})

    # Order time series for OLS next-order prediction (within lookback window)
    order_series = {}
    for date_str, product_map in loc_orders.items():
        d = _parse_date(date_str)
        if d is None or d < start_date:
            continue
        for prod_num, qty in product_map.items():
            normalized_num = _normalize_product_number(prod_num)
            if not normalized_num:
                continue
            display_num = child_to_parent.get(normalized_num, normalized_num)
            try:
                qty_val = float(qty)
            except (ValueError, TypeError):
                qty_val = 0.0
            if qty_val > 0:
                order_series.setdefault(display_num, []).append((d, qty_val))

    # Build per-product result records
    product_results = []

    for prod_num, periods in product_periods.items():
        if not periods:
            continue

        all_order_qtys  = [p['order_qty']  for p in periods]
        all_daily_rates = [p['daily_rate'] for p in periods]

        avg_daily_rate = _mean(all_daily_rates)
        avg_order_qty  = _mean(all_order_qtys)
        member_numbers = member_numbers_by_display.get(prod_num, [prod_num])
        current_stock  = round(sum(float(latest_inv.get(member_num, 0) or 0) for member_num in member_numbers), 2)

        # Predicted next order: OLS on recent order history, fall back to avg
        events = sorted(order_series.get(prod_num, []), key=lambda x: x[0])
        predicted_next_order = round(avg_order_qty, 2)
        if len(events) >= 2:
            dates_e, qtys_e = zip(*events)
            origin = dates_e[0].toordinal()
            x_vals = [(d.toordinal() - origin) for d in dates_e]
            slope, intercept = _linreg(x_vals, list(qtys_e))
            days_ahead = (today - dates_e[0]).days + 7
            predicted_next_order = round(max(0.0, _predict(slope, intercept, days_ahead)), 2)

        # Forward projections
        if avg_daily_rate > 0:
            projected_on_hand_after = round(current_stock + predicted_next_order, 2)
            projected_remaining     = round(
                projected_on_hand_after - avg_daily_rate * days_to_next_count, 2
            )
            burn_down_days = round(
                projected_on_hand_after / avg_daily_rate, 1
            ) if projected_on_hand_after > 0 else 0.0
        else:
            projected_on_hand_after = None
            projected_remaining     = None
            burn_down_days          = None

        info = product_info.get(prod_num, product_lookup.get(prod_num, {}))

        product_results.append({
            'product_number':                prod_num,
            'description':                   info.get('Product Description', ''),
            'brand':                         info.get('Product Brand', ''),
            'group':                         info.get('Group Name', ''),
            'member_product_numbers':        member_numbers,
            'rolled_up_sub_count':           max(0, len(member_numbers) - 1),
            'periods_analyzed':              len(periods),
            'current_stock':                 current_stock,
            'avg_order_qty':                 round(avg_order_qty, 2),
            'avg_daily_rate':                round(avg_daily_rate, 4),
            'predicted_next_order':          predicted_next_order,
            'projected_on_hand_after_order': projected_on_hand_after,
            'projected_remaining_at_count':  projected_remaining,
            'burn_down_days':                burn_down_days,
            'history':                       periods,
        })

    # Sort by group then description for easy scanning
    product_results.sort(key=lambda x: (x['group'], x['description']))

    # Summary: "at risk" = < 3 days remaining, "run out" = <= 0
    at_risk = sum(
        1 for p in product_results
        if p['projected_remaining_at_count'] is not None
        and 0 < p['projected_remaining_at_count'] < p['avg_daily_rate'] * 3
    )
    run_out = sum(
        1 for p in product_results
        if p['projected_remaining_at_count'] is not None
        and p['projected_remaining_at_count'] <= 0
    )

    summary = {
        'total_products':        len(product_results),
        'products_at_risk':      at_risk,
        'products_run_out':      run_out,
        'location':              location,
        'lookback_days':         lookback_days,
        'days_to_next_count':    days_to_next_count,
        'latest_inventory_date': latest_inv_date.isoformat(),
        'periods_analyzed':      len(in_window) - 1,
    }

    return {
        'success':           True,
        'products':          product_results,
        'summary':           summary,
        'location':          location,
        'lookback_days':     lookback_days,
        'days_to_next_count': days_to_next_count,
    }
