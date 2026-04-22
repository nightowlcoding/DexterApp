from __future__ import annotations

import calendar
from typing import Any, Iterable

import pandas as pd


EMPTY_SCHEDULE_COLUMNS = [
    'Name',
    'Type',
    'First Bill Date',
    'Last Bill Date',
    'Typical Bill Day',
    'Estimated Next Bill Date',
    'Frequency',
    'Months Observed',
    'Payments',
    'Total Paid',
    'Average Monthly Bill',
    'Average Payment',
    'Highest Bill',
    'Lowest Bill',
]


EMPTY_MONTHLY_TOTAL_COLUMNS = ['Month', 'Total Paid']


def _find_header_row(df: pd.DataFrame) -> int | None:
    for idx, row in df.head(30).iterrows():
        values = {str(v).strip().lower() for v in row.values if pd.notna(v)}
        if 'name' in values and ('date' in values or 'start date' in values or 'end date' in values):
            return idx
        if 'date' in values and ('name' in values or 'type' in values or 'memo' in values):
            return idx
    return None


def _find_column(columns: Iterable[str], preferred: list[str], contains: list[str]) -> str | None:
    normalized = {str(col).strip().lower(): col for col in columns}
    for key in preferred:
        if key.lower() in normalized:
            return normalized[key.lower()]
    for col in columns:
        col_str = str(col).strip().lower()
        if any(token in col_str for token in contains):
            return col
    return None


def _as_sheet_map(data: Any) -> dict[str, pd.DataFrame]:
    if isinstance(data, dict):
        return {str(name): value.copy() for name, value in data.items() if isinstance(value, pd.DataFrame)}
    if isinstance(data, pd.DataFrame):
        return {'Sheet1': data.copy()}
    return {}


def _promote_headers_if_needed(df: pd.DataFrame) -> pd.DataFrame:
    working = df.copy()
    if working.empty:
        return working

    if all(isinstance(col, int) for col in working.columns) or 'Name' not in working.columns:
        header_row_idx = _find_header_row(working)
        if header_row_idx is not None:
            working.columns = working.iloc[header_row_idx]
            working = working.iloc[header_row_idx + 1 :].reset_index(drop=True)

    working.columns = [str(col).strip() for col in working.columns]
    return working


def _looks_like_summary_sheet(df: pd.DataFrame) -> bool:
    columns = {str(col).strip().lower() for col in df.columns}
    return 'name' in columns and 'start date' in columns and 'end date' in columns


def _select_primary_sheet(data: Any) -> pd.DataFrame:
    sheets = _as_sheet_map(data)
    for name in ['Master', 'Sheet1']:
        if name in sheets:
            return _promote_headers_if_needed(sheets[name])

    for sheet_df in sheets.values():
        working = _promote_headers_if_needed(sheet_df)
        if not working.empty:
            return working

    return pd.DataFrame()


def _prepare_summary_schedule_dataframe(data: Any) -> pd.DataFrame:
    sheets = _as_sheet_map(data)
    if not sheets:
        return pd.DataFrame()

    sheet_names = ['Master'] if 'Master' in sheets else list(sheets.keys())
    frames = []

    for sheet_name in sheet_names:
        working = _promote_headers_if_needed(sheets[sheet_name])
        if working.empty or not _looks_like_summary_sheet(working):
            continue

        checks_col = _find_column(working.columns, ['Checks Written'], ['checks written', 'check'])
        recurring_col = _find_column(working.columns, ['Recurring'], ['recurring'])
        type_col = _find_column(working.columns, ['Type'], ['type'])

        months_observed = pd.to_numeric(working.get('Months Paid', 1), errors='coerce').fillna(1).clip(lower=1)
        payments = pd.to_numeric(working[checks_col], errors='coerce').fillna(months_observed) if checks_col else months_observed

        prepared = pd.DataFrame(
            {
                'Name': working['Name'].astype(str).str.strip(),
                'Type': working[type_col].astype(str).str.strip() if type_col else str(sheet_name),
                'First Bill Date': pd.to_datetime(working['Start Date'], errors='coerce'),
                'Last Bill Date': pd.to_datetime(working['End Date'], errors='coerce'),
                'Months Observed': months_observed.astype(int),
                'Payments': payments.fillna(1).astype(int),
                'Total Paid': pd.to_numeric(working.get('Total Paid', 0), errors='coerce').fillna(0.0),
                'Average Monthly Bill': pd.to_numeric(working.get('Average Paid', 0), errors='coerce').fillna(0.0),
                'Average Payment': pd.to_numeric(working.get('Average Per Check', 0), errors='coerce').fillna(0.0),
                'Highest Bill': pd.to_numeric(working.get('Highest Bill', 0), errors='coerce').fillna(0.0),
                'Lowest Bill': pd.to_numeric(working.get('Lowest Bill', 0), errors='coerce').fillna(0.0),
                'Recurring': working[recurring_col].astype(str).str.lower().isin(['true', '1', 'yes']) if recurring_col else False,
            }
        )

        prepared = prepared.dropna(subset=['First Bill Date', 'Last Bill Date'])
        prepared = prepared[prepared['Name'].ne('') & prepared['Name'].ne('nan')]
        frames.append(prepared)

    if not frames:
        return pd.DataFrame()

    result = pd.concat(frames, ignore_index=True)
    result = result.drop_duplicates(subset=['Name', 'Type', 'Last Bill Date'])
    return result.sort_values(['Last Bill Date', 'Name']).reset_index(drop=True)


def prepare_quickbooks_dataframe(data: Any) -> pd.DataFrame:
    working = _select_primary_sheet(data)
    if working.empty:
        return pd.DataFrame(columns=['Date', 'Name', 'Debit', 'Type', 'Num'])

    date_col = _find_column(working.columns, ['Date'], ['date'])
    name_col = _find_column(working.columns, ['Name'], ['name', 'vendor', 'payee'])
    amount_col = _find_column(working.columns, ['Debit', 'Amount'], ['debit', 'amount'])
    type_col = _find_column(working.columns, ['Type'], ['type'])
    num_col = _find_column(working.columns, ['Num', 'No.'], ['num', 'check'])

    if not date_col or not name_col or not amount_col:
        return pd.DataFrame(columns=['Date', 'Name', 'Debit', 'Type', 'Num'])

    prepared = pd.DataFrame(
        {
            'Date': pd.to_datetime(working[date_col], errors='coerce'),
            'Name': working[name_col].astype(str).str.strip(),
            'Debit': pd.to_numeric(working[amount_col], errors='coerce').fillna(0).abs(),
            'Type': working[type_col].astype(str).str.strip() if type_col else '',
            'Num': working[num_col].astype(str).str.strip() if num_col else '',
        }
    )

    prepared = prepared.dropna(subset=['Date'])
    prepared = prepared[prepared['Name'].ne('') & prepared['Name'].ne('nan')]
    prepared = prepared[prepared['Debit'] > 0]

    payroll_mask = prepared['Type'].astype(str).str.lower().str.contains(
        'payroll|paycheck|direct deposit', na=False
    )
    prepared = prepared[~payroll_mask].copy()

    return prepared.reset_index(drop=True)


def _classify_frequency(median_gap_days: float | None, recurring: bool = False, months_observed: int | None = None) -> str:
    if median_gap_days is None or pd.isna(median_gap_days):
        if recurring or (months_observed is not None and months_observed > 1):
            return 'Monthly'
        return 'Single Payment'
    if 25 <= median_gap_days <= 35:
        return 'Monthly'
    if 10 <= median_gap_days <= 18:
        return 'Biweekly'
    if 5 <= median_gap_days <= 9:
        return 'Weekly'
    return 'Irregular'


def _estimate_next_bill_date(last_date: pd.Timestamp, typical_day: int, frequency: str = 'Monthly') -> pd.Timestamp:
    if frequency == 'Weekly':
        return last_date + pd.Timedelta(days=7)
    if frequency == 'Biweekly':
        return last_date + pd.Timedelta(days=14)

    next_month = (last_date + pd.offsets.MonthBegin(1)).to_pydatetime()
    year = next_month.year
    month = next_month.month
    day = min(max(int(typical_day), 1), calendar.monthrange(year, month)[1])
    return pd.Timestamp(year=year, month=month, day=day)


def build_monthly_bill_schedule(data: Any) -> pd.DataFrame:
    summary_prepared = _prepare_summary_schedule_dataframe(data)
    if not summary_prepared.empty:
        rows = []
        for _, row in summary_prepared.iterrows():
            last_date = row['Last Bill Date']
            first_date = row['First Bill Date']
            months_observed = int(row['Months Observed']) if pd.notna(row['Months Observed']) else 1
            payments = int(row['Payments']) if pd.notna(row['Payments']) else max(1, months_observed)
            recurring = bool(row.get('Recurring', False))
            frequency = _classify_frequency(None, recurring=recurring, months_observed=months_observed)
            typical_day = int(last_date.day)
            next_bill = _estimate_next_bill_date(last_date, typical_day, frequency)

            rows.append(
                {
                    'Name': row['Name'],
                    'Type': row.get('Type', ''),
                    'First Bill Date': first_date.strftime('%Y-%m-%d'),
                    'Last Bill Date': last_date.strftime('%Y-%m-%d'),
                    'Typical Bill Day': typical_day,
                    'Estimated Next Bill Date': next_bill.strftime('%Y-%m-%d'),
                    'Frequency': frequency,
                    'Months Observed': months_observed,
                    'Payments': payments,
                    'Total Paid': round(float(row['Total Paid']), 2),
                    'Average Monthly Bill': round(float(row['Average Monthly Bill']), 2),
                    'Average Payment': round(float(row['Average Payment']), 2),
                    'Highest Bill': round(float(row['Highest Bill']), 2),
                    'Lowest Bill': round(float(row['Lowest Bill']), 2),
                }
            )

        result = pd.DataFrame(rows)
        return result.sort_values(['Estimated Next Bill Date', 'Name']).reset_index(drop=True)

    prepared = prepare_quickbooks_dataframe(data)
    if prepared.empty:
        return pd.DataFrame(columns=EMPTY_SCHEDULE_COLUMNS)

    rows = []
    for name, group in prepared.groupby('Name'):
        ordered = group.sort_values('Date')
        first_date = ordered['Date'].min()
        last_date = ordered['Date'].max()
        span_months = (last_date.year - first_date.year) * 12 + (last_date.month - first_date.month) + 1
        payments = int(ordered['Num'].replace('', pd.NA).dropna().nunique()) if 'Num' in ordered.columns else len(ordered)
        if payments == 0:
            payments = len(ordered)

        median_gap = ordered['Date'].diff().dt.days.dropna().median()
        frequency = _classify_frequency(median_gap, months_observed=span_months)
        typical_day = int(round(ordered['Date'].dt.day.median()))
        next_bill = _estimate_next_bill_date(last_date, typical_day, frequency)
        total_paid = float(ordered['Debit'].sum())
        type_value = str(ordered['Type'].dropna().iloc[0]) if 'Type' in ordered.columns and not ordered['Type'].dropna().empty else ''

        rows.append(
            {
                'Name': name,
                'Type': type_value,
                'First Bill Date': first_date.strftime('%Y-%m-%d'),
                'Last Bill Date': last_date.strftime('%Y-%m-%d'),
                'Typical Bill Day': typical_day,
                'Estimated Next Bill Date': next_bill.strftime('%Y-%m-%d'),
                'Frequency': frequency,
                'Months Observed': span_months,
                'Payments': payments,
                'Total Paid': round(total_paid, 2),
                'Average Monthly Bill': round(total_paid / span_months if span_months else 0, 2),
                'Average Payment': round(total_paid / payments if payments else 0, 2),
                'Highest Bill': round(float(ordered['Debit'].max()), 2),
                'Lowest Bill': round(float(ordered['Debit'].min()), 2),
            }
        )

    result = pd.DataFrame(rows)
    if not result.empty:
        result = result.sort_values(['Estimated Next Bill Date', 'Name']).reset_index(drop=True)
    return result


def build_bill_calendar(schedule_df: pd.DataFrame, year: int | None = None, month: int | None = None) -> pd.DataFrame:
    day_columns = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday']
    if schedule_df is None or schedule_df.empty or 'Estimated Next Bill Date' not in schedule_df.columns:
        return pd.DataFrame(columns=day_columns)

    working = schedule_df.copy()
    working['Estimated Next Bill Date'] = pd.to_datetime(working['Estimated Next Bill Date'], errors='coerce')
    working = working.dropna(subset=['Estimated Next Bill Date'])
    if working.empty:
        return pd.DataFrame(columns=day_columns)

    if year is None or month is None:
        first_due = working['Estimated Next Bill Date'].min()
        year = int(first_due.year)
        month = int(first_due.month)

    filtered = working[
        (working['Estimated Next Bill Date'].dt.year == year)
        & (working['Estimated Next Bill Date'].dt.month == month)
    ].copy()

    calendar_rows = []
    month_layout = calendar.Calendar(firstweekday=6).monthdayscalendar(year, month)
    for week in month_layout:
        row = {}
        for day_name, day_number in zip(day_columns, week):
            if day_number == 0:
                row[day_name] = ''
                continue

            lines = [str(day_number)]
            entries = filtered[filtered['Estimated Next Bill Date'].dt.day == day_number].sort_values('Name')
            for _, entry in entries.iterrows():
                name = str(entry.get('Name', '')).strip()
                type_label = str(entry.get('Type', '')).strip()
                avg_amount = pd.to_numeric(entry.get('Average Monthly Bill', 0), errors='coerce')
                if pd.isna(avg_amount):
                    avg_amount = 0.0

                item_line = f"- {name}"
                if type_label and type_label.lower() != 'nan':
                    item_line += f" ({type_label})"
                if float(avg_amount) > 0:
                    item_line += f" - ${float(avg_amount):,.2f}"
                lines.append(item_line)

            row[day_name] = '\n'.join(lines)
        calendar_rows.append(row)

    return pd.DataFrame(calendar_rows, columns=day_columns)


def build_monthly_totals(data: Any) -> pd.DataFrame:
    prepared = prepare_quickbooks_dataframe(data)
    if not prepared.empty:
        monthly = prepared.copy()
        monthly['Month'] = monthly['Date'].dt.to_period('M').astype(str)
        result = monthly.groupby('Month', as_index=False)['Debit'].sum()
        result = result.rename(columns={'Debit': 'Total Paid'})
        result['Total Paid'] = result['Total Paid'].round(2)
        return result.sort_values('Month').reset_index(drop=True)

    summary_prepared = _prepare_summary_schedule_dataframe(data)
    if not summary_prepared.empty:
        recurring = summary_prepared[
            summary_prepared['Recurring'] | (summary_prepared['Months Observed'] > 1)
        ].copy()
        if recurring.empty:
            recurring = summary_prepared.copy()
        estimated_total = round(float(recurring['Average Monthly Bill'].sum()), 2)
        return pd.DataFrame([{'Month': 'Estimated Monthly', 'Total Paid': estimated_total}])

    return pd.DataFrame(columns=EMPTY_MONTHLY_TOTAL_COLUMNS)
