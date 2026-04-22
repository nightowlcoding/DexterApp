import pandas as pd
from collections import defaultdict
import io
import os
import sys
import subprocess

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(CURRENT_DIR)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from billaverage_monthly_utils import build_bill_calendar, build_monthly_bill_schedule, build_monthly_totals


def ensure_streamlit_available():
    try:
        import streamlit as st_module
        return st_module
    except ModuleNotFoundError:
        repo_python = os.path.join(REPO_ROOT, 'venv', 'Scripts', 'python.exe')
        if os.path.exists(repo_python) and os.path.abspath(sys.executable).lower() != os.path.abspath(repo_python).lower():
            command = [repo_python, '-m', 'streamlit', 'run', os.path.abspath(__file__)]
            command.extend(sys.argv[1:])
            print('Streamlit not found in the current interpreter. Relaunching with the project venv...')
            result = subprocess.run(command)
            raise SystemExit(result.returncode)
        raise


def ensure_streamlit_run_context():
    """Auto-relaunch with Streamlit if started via plain Python."""
    try:
        from streamlit.runtime.scriptrunner import get_script_run_ctx
    except Exception:
        return

    if get_script_run_ctx() is None:
        script_path = os.path.abspath(__file__)
        rel_path = os.path.relpath(script_path, os.getcwd())
        command = [sys.executable, "-m", "streamlit", "run", rel_path]
        command.extend(sys.argv[1:])
        print("Launching Streamlit app...")
        print(" ".join(command))
        result = subprocess.run(command)
        raise SystemExit(result.returncode)


st = ensure_streamlit_available()
ensure_streamlit_run_context()

# Category mapping
CATEGORY_MAP = {
    "Food Expense": [
        "Big House Burgers Kingsville", "CC Produce", "Corpus Christi Produce",
        "M&M Ramos Distribution", "MCM Bread and Sweets", "MCM Bread & Sweets", "US Foods",
        "Cash & Carry", "Pepsi Cola", "Pepsi-Cola"
    ],
    "Beer Expense": [
        "Andrew's Distributors", "L&F Distributors"
    ],
    "Liquor Expenses": [
        "The Jigger", "Jigger", "Discount Liquor"
    ],
    "Payroll Expense": [
        "Hourly Regular", "Hourly OT", "Manager Salary", "Assistant Manager",
        "Admin", "Vacation", "Bonus"
    ],
    "Utility Expense": [
        "Centerpoint", "Center Point", "CenterPoint Energy", "Constellation", "Directv", "Jim Wells",
        "Jim wells County Appraisal District", "NuCo2", "STGR", "Spectrum",
        "Toast", "Easy", "City of Kingsville", "City of Alice"
    ],
    "Maintenance": [
        "Repair", "Maintenance", "Service Call", "Plumbing", "HVAC", "Electrical",
        "Capital Kleen Air Inc", "Next Level", "Guard Master"
    ],
    "Tax & Licenses": [
        "Tax", "License", "Permit", "Registration", "State Comptroller", "IRS"
    ],
    "Insurance": [
        "Insurance", "Policy", "Premium"
    ],
    "Advertising": [
        "Ad", "Advertising", "Marketing", "Promotion"
    ],
    "Office Supplies": [
        "Office", "Supplies", "Stationery", "Printer", "Ink"
    ],
    "Bank Fees": [
        "Bank Fee", "Service Charge", "Overdraft", "Wire Fee"
    ],
    "Entertainment": [
        "Entertainment", "Music", "DJ", "Band"
    ]
}

# Payroll mapping
PAYROLL_MAP = {
    "Hourly Regular": ["Regular Hours"],
    "Hourly OT": ["Overtime Hours", "OT Hours"],
    "Manager Salary": ["Manager"],
    "Assistant Manager": ["Assistant Manager", "Asst Manager"],
    "Admin": ["Administrative", "Admin"],
    "Vacation": ["Vacation", "PTO"],
    "Bonus": ["Bonus"]
}

def get_category(name, payroll_name):
    """Determine category based on name or payroll name"""
    for category, keywords in CATEGORY_MAP.items():
        for keyword in keywords:
            if keyword.lower() in (str(name) or '').lower() or keyword.lower() in (str(payroll_name) or '').lower():
                return category
    return "Other"

def get_payroll_category(payroll_type):
    """Determine payroll category"""
    for category, keywords in PAYROLL_MAP.items():
        for keyword in keywords:
            if keyword.lower() in (str(payroll_type) or '').lower():
                return category
    return "Other Payroll"

def get_primary_frame(df_or_sheets):
    if isinstance(df_or_sheets, dict):
        if 'Master' in df_or_sheets:
            return df_or_sheets['Master'].copy()
        if 'Sheet1' in df_or_sheets:
            return df_or_sheets['Sheet1'].copy()
        for sheet_df in df_or_sheets.values():
            if isinstance(sheet_df, pd.DataFrame) and not sheet_df.empty:
                return sheet_df.copy()
        return pd.DataFrame()
    return df_or_sheets.copy()


def process_excel_file(df):
    """Process the uploaded Excel file and generate all data"""
    monthly_schedule_df = build_monthly_bill_schedule(df)
    monthly_totals_df = build_monthly_totals(df)
    df = get_primary_frame(df)

    if df.empty:
        empty_summary = pd.DataFrame(columns=['Name', 'Amount'])
        empty_payroll = pd.DataFrame(columns=['Payroll Type', 'Amount'])
        empty_sorted = pd.DataFrame(columns=['Category', 'Name', 'Amount'])
        empty_budget = pd.DataFrame(columns=['Name', 'Category', 'Annual Expense', 'Monthly Budget', 'Weekly Budget'])
        return empty_summary, empty_payroll, empty_sorted, empty_budget, monthly_schedule_df, monthly_totals_df

    # Find header row
    header_row_idx = None
    for i, row in df.iterrows():
        if 'Type' in row.values or 'Name' in row.values:
            header_row_idx = i
            break
    
    if header_row_idx is None:
        empty_summary = pd.DataFrame(columns=['Name', 'Amount'])
        empty_payroll = pd.DataFrame(columns=['Payroll Type', 'Amount'])
        empty_sorted = pd.DataFrame(columns=['Category', 'Name', 'Amount'])
        empty_budget = pd.DataFrame(columns=['Name', 'Category', 'Annual Expense', 'Monthly Budget', 'Weekly Budget'])
        return empty_summary, empty_payroll, empty_sorted, empty_budget, monthly_schedule_df, monthly_totals_df
    
    # Set header
    df.columns = df.iloc[header_row_idx]
    df = df.iloc[header_row_idx + 1:].reset_index(drop=True)
    
    # Get column names
    name_col = 'Name' if 'Name' in df.columns else df.columns[-1]
    payroll_col = 'Type' if 'Type' in df.columns else df.columns[0]
    
    # Find amount column
    amount_col = None
    for col in df.columns:
        col_lower = str(col).lower()
        if 'amount' in col_lower or 'debit' in col_lower or 'total paid' in col_lower:
            amount_col = col
            break
    if not amount_col:
        amount_col = df.columns[-2]
    
    # Generate summary
    summary_data = defaultdict(float)
    for _, row in df.iterrows():
        name = row.get(name_col, '')
        payroll_name = row.get(payroll_col, '')
        try:
            amount = float(row.get(amount_col, 0) or 0)
        except:
            amount = 0
        category = get_category(name, payroll_name)
        summary_data[name] += amount
    
    summary_df = pd.DataFrame([
        {'Name': name, 'Amount': f"${amount:,.2f}"}
        for name, amount in summary_data.items()
    ])
    
    # Generate payroll summary
    payroll_data = defaultdict(float)
    for _, row in df.iterrows():
        payroll_type = row.get(payroll_col, '')
        try:
            amount = float(row.get(amount_col, 0) or 0)
        except:
            amount = 0
        payroll_cat = get_payroll_category(payroll_type)
        if payroll_cat != "Other Payroll":
            payroll_data[payroll_cat] += amount
    
    payroll_df = pd.DataFrame([
        {'Payroll Type': cat, 'Amount': f"${amount:,.2f}"}
        for cat, amount in payroll_data.items()
    ])
    
    # Generate sorted by category
    categories = ["Food Expense", "Beer Expense", "Liquor Expenses", "Utility Expense", 
                  "Maintenance", "Entertainment"]
    rows = []
    for cat in categories:
        cat_df = df[df.apply(lambda row: get_category(row.get(name_col, ''), 
                                                       row.get(payroll_col, '')) == cat, axis=1)]
        if not cat_df.empty:
            rows.append({'Category': f"{cat} (Expense)", 'Name': '', 'Amount': ''})
            for _, row in cat_df.iterrows():
                name = row.get(name_col, '')
                try:
                    amount = float(row.get(amount_col, 0) or 0)
                except:
                    amount = 0
                rows.append({'Category': '', 'Name': name, 'Amount': f"${amount:,.2f}"})
            total = sum([float(r['Amount'].replace('$','').replace(',','')) 
                        for r in rows if r['Category'] == '' and r['Amount'] != ''])
            rows.append({'Category': '', 'Name': f"Total {cat} Expense", 'Amount': f"${total:,.2f}"})
    
    sorted_df = pd.DataFrame(rows)
    
    # Generate budget table (group by Name and Category, sum annual expense)
    budget_data = []
    for _, row in df.iterrows():
        name = str(row.get(name_col, '')).strip()
        payroll_name = str(row.get(payroll_col, '')).strip()
        try:
            amount = float(row.get(amount_col, 0) or 0)
        except:
            amount = 0.0
        category = get_category(name, payroll_name)
        if name and amount != 0 and category in categories:
            budget_data.append({'Name': name, 'Category': category, 'Annual Expense': amount})

    # Group by Name and Category, sum annual expense
    if budget_data:
        budget_df_raw = pd.DataFrame(budget_data)
        budget_df_grouped = budget_df_raw.groupby(['Name', 'Category'], as_index=False).agg({'Annual Expense': 'sum'})
        budget_df_grouped['Monthly Budget'] = budget_df_grouped['Annual Expense'] / 12
        budget_df_grouped['Weekly Budget'] = budget_df_grouped['Annual Expense'] / 52
        # Format columns
        budget_df_grouped['Annual Expense'] = budget_df_grouped['Annual Expense'].apply(lambda x: f"${x:,.2f}")
        budget_df_grouped['Monthly Budget'] = budget_df_grouped['Monthly Budget'].apply(lambda x: f"${x:,.2f}")
        budget_df_grouped['Weekly Budget'] = budget_df_grouped['Weekly Budget'].apply(lambda x: f"${x:,.2f}")
        budget_df = budget_df_grouped[['Name', 'Category', 'Annual Expense', 'Monthly Budget', 'Weekly Budget']]
    else:
        budget_df = pd.DataFrame(columns=['Name', 'Category', 'Annual Expense', 'Monthly Budget', 'Weekly Budget'])
    
    return summary_df, payroll_df, sorted_df, budget_df, monthly_schedule_df, monthly_totals_df

def compare_budget(budget_csv_df, budget_tab_df):
    """Compare budget CSV with actual budget tab data"""
    if budget_csv_df.empty or budget_tab_df.empty:
        return pd.DataFrame()

    # Try to import fuzzywuzzy for fuzzy matching, fallback if not available
    try:
        from fuzzywuzzy import process as fuzzy_process
    except ImportError:
        fuzzy_process = None

    # Extract actual expenses from budget tab
    actual_expenses = {}
    for _, row in budget_tab_df.iterrows():
        name = str(row.get('Name', '')).strip().lower()
        category = str(row.get('Category', '')).strip().lower()
        if not name or not category:
            continue
        annual_str = str(row.get('Annual Expense', '0')).replace('$', '').replace(',', '')
        try:
            annual_amount = float(annual_str) if annual_str else 0.0
            actual_expenses[name] = {
                'amount': annual_amount,
                'category': category,
                'display_name': row.get('Name', '')
            }
        except:
            pass

    matched_actuals = set()
    comparison_rows = []
    for _, budget_row in budget_csv_df.iterrows():
        budget_name = str(budget_row.get('Name', '')).strip()
        category = str(budget_row.get('Category', '')).strip()
        if not budget_name:
            continue
        # For Utility Expense, use Monthly Budget; for others use Weekly Budget
        if category == 'Utility Expense':
            budget_str = str(budget_row.get('Monthly Budget', '0')).replace('$', '').replace(',', '')
            budget_period = 'Monthly'
        else:
            budget_str = str(budget_row.get('Weekly Budget', '0')).replace('$', '').replace(',', '')
            budget_period = 'Weekly'
        try:
            budget_amount = float(budget_str) if budget_str else 0.0
        except:
            budget_amount = 0.0
        # Find matching actual expense (case-insensitive, trimmed, fuzzy if available)
        budget_name_key = budget_name.strip().lower()
        actual_data = None
        match_name = None
        if budget_name_key in actual_expenses:
            actual_data = actual_expenses[budget_name_key]
            match_name = budget_name_key
        elif fuzzy_process:
            # Use fuzzy matching with a threshold
            choices = list(actual_expenses.keys())
            match, score = fuzzy_process.extractOne(budget_name_key, choices)
            if score >= 90:
                actual_data = actual_expenses[match]
                match_name = match
        else:
            # fallback: substring match
            for actual_name in actual_expenses:
                if budget_name_key in actual_name or actual_name in budget_name_key:
                    actual_data = actual_expenses[actual_name]
                    match_name = actual_name
                    break
        if actual_data:
            actual_amount = actual_data['amount']
            actual_display_name = actual_data['display_name']
            variance = actual_amount - budget_amount
            variance_pct = (variance / budget_amount * 100) if budget_amount != 0 else 0.0
            status = '⚠️ Over' if variance > 0 else '✅ Under' if variance < 0 else '✓ On Track'
            comparison_rows.append({
                'Budget Name': budget_name,
                'Actual Name': actual_display_name,
                'Category': category,
                f'{budget_period} Budget': f"${budget_amount:,.2f}",
                'Actual Expense': f"${actual_amount:,.2f}",
                'Variance ($)': f"${variance:,.2f}",
                'Variance (%)': f"{variance_pct:,.1f}%",
                'Status': status
            })
            matched_actuals.add(match_name)
        else:
            # No match found in actuals
            comparison_rows.append({
                'Budget Name': budget_name,
                'Actual Name': '(No Match)',
                'Category': category,
                f'{budget_period} Budget': f"${budget_amount:,.2f}",
                'Actual Expense': '$0.00',
                'Variance ($)': f"-${budget_amount:,.2f}",
                'Variance (%)': '-100.0%',
                'Status': '❓ No Actual'
            })

    # Add unmatched actuals
    for actual_name, actual_data in actual_expenses.items():
        if actual_name not in matched_actuals:
            actual_amount = actual_data['amount']
            actual_display_name = actual_data['display_name']
            category = actual_data['category']
            comparison_rows.append({
                'Budget Name': '(No Match)',
                'Actual Name': actual_display_name,
                'Category': category,
                'Monthly Budget': '$0.00',
                'Weekly Budget': '$0.00',
                'Actual Expense': f"${actual_amount:,.2f}",
                'Variance ($)': f"${actual_amount:,.2f}",
                'Variance (%)': 'N/A',
                'Status': '❓ No Budget'
            })

    comparison_df = pd.DataFrame(comparison_rows)
    if not comparison_df.empty:
        comparison_df = comparison_df.sort_values(['Category', 'Budget Name']).reset_index(drop=True)
    return comparison_df

# Streamlit App
st.set_page_config(page_title="Expense Budget Analyzer", page_icon="💰", layout="wide")

st.title("💰 Expense Budget Analyzer")
st.markdown("---")

# Initialize session state
if 'summary_df' not in st.session_state:
    st.session_state.summary_df = None
if 'payroll_df' not in st.session_state:
    st.session_state.payroll_df = None
if 'sorted_df' not in st.session_state:
    st.session_state.sorted_df = None
if 'budget_df' not in st.session_state:
    st.session_state.budget_df = None
if 'budget_csv_df' not in st.session_state:
    st.session_state.budget_csv_df = None
if 'comparison_df' not in st.session_state:
    st.session_state.comparison_df = None
if 'monthly_schedule_df' not in st.session_state:
    st.session_state.monthly_schedule_df = None
if 'monthly_totals_df' not in st.session_state:
    st.session_state.monthly_totals_df = None

# Sidebar for file uploads
with st.sidebar:

    st.header("📂 Upload Files")
    st.subheader("Step 1: Upload QuickBooks Report")
    pl_file = st.file_uploader("Upload P&L, Detail, or Yearly Summary Excel File", type=['xlsx', 'xlsm', 'xls'], key='pl_upload')
    pl_path = st.text_input("Or enter Excel file path", value="", key="pl_path")
    clean_pl_path = pl_path.strip().strip('"').strip("'")
    process_pl = st.button("Process Report", type="primary")

    if process_pl:
        df = None
        if pl_file is not None:
            with st.spinner("Processing uploaded P&L file..."):
                try:
                    df = pd.read_excel(pl_file, sheet_name=None, header=None, engine="openpyxl")
                    if isinstance(df, dict) and len(df) == 1:
                        df = next(iter(df.values()))
                except Exception:
                    try:
                        df = pd.read_excel(pl_file, header=None, engine="openpyxl")
                    except Exception as e:
                        st.error(f"❌ Error reading uploaded file: {e}")
        elif pl_path:
            with st.spinner(f"Processing file from path: {clean_pl_path}"):
                import os
                if os.path.exists(clean_pl_path):
                    try:
                        df = pd.read_excel(clean_pl_path, sheet_name=None, header=None, engine="openpyxl")
                        if isinstance(df, dict) and len(df) == 1:
                            df = next(iter(df.values()))
                    except Exception:
                        try:
                            df = pd.read_excel(clean_pl_path, header=None, engine="openpyxl")
                        except Exception as e:
                            st.error(f"❌ Error reading file from path: {e}")
                else:
                    st.error("❌ File path does not exist.")
        else:
            st.warning("Please upload a file or enter a valid path.")

        if df is not None:
            summary, payroll, sorted_data, budget, monthly_schedule, monthly_totals = process_excel_file(df)
            st.session_state.summary_df = summary
            st.session_state.payroll_df = payroll
            st.session_state.sorted_df = sorted_data
            st.session_state.budget_df = budget
            st.session_state.monthly_schedule_df = monthly_schedule
            st.session_state.monthly_totals_df = monthly_totals
            st.success("✅ Report processed successfully, including monthly bill dates!")
            if monthly_schedule is None or monthly_schedule.empty:
                st.warning("⚠️ No bill-date history was detected in this file. Try a QuickBooks Detail report or the yearly summary workbook with Start Date and End Date columns.")

    st.markdown("---")
    
    st.subheader("Step 2: Upload Budget CSV")
    budget_file = st.file_uploader("Upload Budget CSV", type=['csv'], key='budget_upload')
    
    if budget_file:
        if st.button("Load Budget", type="primary"):
            with st.spinner("Loading budget..."):
                st.session_state.budget_csv_df = pd.read_csv(budget_file)
                st.success("✅ Budget loaded successfully!")
    
    st.markdown("---")
    
    st.subheader("Step 3: Compare")
    if st.button("🔍 Compare Budget vs Actual", type="primary", disabled=(st.session_state.budget_csv_df is None or st.session_state.budget_df is None)):
        with st.spinner("Generating comparison..."):
            comparison = compare_budget(st.session_state.budget_csv_df, st.session_state.budget_df)
            st.session_state.comparison_df = comparison
            if not comparison.empty:
                st.success(f"✅ Comparison generated with {len(comparison)} expenses!")
            else:
                st.warning("⚠️ No matching expenses found")

# Main content area with tabs
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs(["📊 Summary", "👥 Payroll", "📑 Sorted by Category", "💼 Budget", "🗓️ Monthly Bill Dates", "📈 Budget vs Actual"])

with tab1:
    st.header("Summary")
    if st.session_state.summary_df is not None:
        st.dataframe(st.session_state.summary_df, width='stretch', hide_index=True, height=600)
        
        # Export button
        csv = st.session_state.summary_df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Export to CSV", csv, "summary.csv", "text/csv")
    else:
        st.info("👆 Upload and process a P&L file to see summary data")

with tab2:
    st.header("Payroll")
    if st.session_state.payroll_df is not None:
        st.dataframe(st.session_state.payroll_df, width='stretch', hide_index=True, height=600)
        
        csv = st.session_state.payroll_df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Export to CSV", csv, "payroll.csv", "text/csv")
    else:
        st.info("👆 Upload and process a P&L file to see payroll data")

with tab3:
    st.header("Sorted by Category")
    if st.session_state.sorted_df is not None:
        st.dataframe(st.session_state.sorted_df, width='stretch', hide_index=True, height=600)
        
        csv = st.session_state.sorted_df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Export to CSV", csv, "sorted_by_category.csv", "text/csv")
    else:
        st.info("👆 Upload and process a P&L file to see sorted data")

with tab4:
    st.header("Budget")
    if st.session_state.budget_df is not None:
        st.dataframe(st.session_state.budget_df, width='stretch', hide_index=True, height=600)
        
        csv = st.session_state.budget_df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Export to CSV", csv, "budget.csv", "text/csv")
    else:
        st.info("👆 Upload and process a P&L file to see budget data")

with tab5:
    st.header("Monthly Bill Dates")
    if st.session_state.monthly_schedule_df is not None and not st.session_state.monthly_schedule_df.empty:
        st.caption("Built from your QuickBooks date history to estimate the usual bill day and next expected bill date.")

        schedule_view = st.session_state.monthly_schedule_df.copy()
        schedule_view['Estimated Next Bill Date'] = pd.to_datetime(schedule_view['Estimated Next Bill Date'], errors='coerce')
        month_options = sorted(schedule_view['Estimated Next Bill Date'].dropna().dt.to_period('M').astype(str).unique().tolist())

        if month_options:
            selected_month = st.selectbox("Calendar month", month_options, key='calendar_month_view')
            selected_period = pd.Period(selected_month, freq='M')
            calendar_df = build_bill_calendar(st.session_state.monthly_schedule_df, selected_period.year, selected_period.month)
            st.subheader(f"Calendar View — {selected_period.strftime('%B %Y')}")
            st.table(calendar_df)

        st.subheader("Detailed Bill Schedule")
        st.dataframe(st.session_state.monthly_schedule_df, width='stretch', hide_index=True, height=500)

        if st.session_state.monthly_totals_df is not None and not st.session_state.monthly_totals_df.empty:
            st.subheader("Monthly Totals")
            st.bar_chart(st.session_state.monthly_totals_df.set_index('Month'))

        csv = st.session_state.monthly_schedule_df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Export Monthly Bill Dates", csv, "monthly_bill_dates.csv", "text/csv")
    else:
        st.info("👆 Process your 2025 QuickBooks report to see recurring monthly bill dates")

with tab6:
    st.header("Budget vs Actual Comparison")
    if st.session_state.comparison_df is not None and not st.session_state.comparison_df.empty:
        # Style the dataframe with better contrast
        def highlight_status(row):
            if '⚠️ Over' in str(row['Status']):
                return ['background-color: #ff6b6b; color: white; font-weight: bold'] * len(row)
            elif '✅ Under' in str(row['Status']):
                return ['background-color: #51cf66; color: white; font-weight: bold'] * len(row)
            else:
                return ['background-color: #228be6; color: white; font-weight: bold'] * len(row)
        
        styled_df = st.session_state.comparison_df.style.apply(highlight_status, axis=1)
        st.dataframe(styled_df, width='stretch', hide_index=True, height=600)
        
        # Summary metrics
        col1, col2, col3 = st.columns(3)
        over_budget = len([r for _, r in st.session_state.comparison_df.iterrows() if '⚠️ Over' in str(r['Status'])])
        under_budget = len([r for _, r in st.session_state.comparison_df.iterrows() if '✅ Under' in str(r['Status'])])
        on_track = len([r for _, r in st.session_state.comparison_df.iterrows() if '✓ On Track' in str(r['Status'])])
        
        col1.metric("⚠️ Over Budget", over_budget)
        col2.metric("✅ Under Budget", under_budget)
        col3.metric("✓ On Track", on_track)
        
        csv = st.session_state.comparison_df.to_csv(index=False).encode('utf-8')
        st.download_button("📥 Export Comparison to CSV", csv, "budget_vs_actual.csv", "text/csv")
    else:
        st.info("👆 Load both P&L and Budget CSV files, then click 'Compare Budget vs Actual'")

# Footer
st.markdown("---")
st.markdown("Made with ❤️ using Streamlit")
