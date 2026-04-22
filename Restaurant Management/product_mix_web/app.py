"""Flask web application for Product Mix Database"""

from flask import Flask, render_template, request, jsonify, send_file
from pathlib import Path
from datetime import datetime, timedelta
from werkzeug.utils import secure_filename
import logging
import json
from io import BytesIO
import os

# Add parent directory to path
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))

from product_mix_db import ProductMixDB, ExcelImportHandler, init_default_categories, ImportHistory

# Configuration
BASE_DIR = Path(__file__).parent
UPLOAD_FOLDER = BASE_DIR / 'uploads'
ALLOWED_EXTENSIONS = {'.xlsx', '.xls', '.csv'}
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB

# Create app
app = Flask(__name__, template_folder=str(BASE_DIR / 'templates'))
app.config['UPLOAD_FOLDER'] = str(UPLOAD_FOLDER)
app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE

# Initialize database
db = ProductMixDB(Path(__file__).parent.parent / 'product_mix_db' / 'product_mix.db')
db.init_db()
init_default_categories(db)

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create uploads directory
UPLOAD_FOLDER.mkdir(exist_ok=True)


# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def allowed_file(filename):
    """Check if file extension is allowed"""
    return Path(filename).suffix.lower() in ALLOWED_EXTENSIONS


def get_date_range(days_back: int = 30) -> tuple:
    """Get date range for queries"""
    end_date = datetime.now().date()
    start_date = end_date - timedelta(days=days_back)
    return str(start_date), str(end_date)


# ============================================================================
# MAIN DASHBOARD ROUTES
# ============================================================================

@app.route('/')
def dashboard():
    """Main dashboard page"""
    try:
        # Get recent statistics
        start_date, end_date = get_date_range(30)

        # Count of products tracked
        categories = db.get_all_categories()
        total_categories = len(categories)

        # Get recent imports
        import_history = db.get_import_history(limit=5)
        import_history_formatted = [ImportHistory.from_db_row(r) for r in import_history]

        # Get trending products
        trending = db.get_trending_products(start_date, end_date, limit=10)

        context = {
            'total_categories': total_categories,
            'import_history': [h.__dict__ for h in import_history_formatted],
            'trending_products': trending[:5] if trending else [],
            'date_range': f"{start_date} to {end_date}"
        }

        return render_template('dashboard.html', **context)

    except Exception as e:
        logger.error(f"Dashboard error: {e}")
        return render_template('error.html', error=str(e)), 500


# ============================================================================
# UPLOAD ROUTES
# ============================================================================

@app.route('/upload')
def upload_page():
    """Upload page"""
    return render_template('upload.html')


@app.route('/api/product-mix/bulk-upload', methods=['POST'])
def bulk_upload():
    """
    Handle bulk upload of multiple Excel files

    Expected:
        - Multiple files in request.files
        - Optional: location_id in form data
    """
    try:
        if 'files' not in request.files:
            return jsonify({'error': 'No files provided'}), 400

        files = request.files.getlist('files')
        location_id = request.form.get('location_id')

        if not files:
            return jsonify({'error': 'No files selected'}), 400

        # Validate files
        invalid_files = [f.filename for f in files if not allowed_file(f.filename)]
        if invalid_files:
            return jsonify({
                'error': f"Invalid file types: {', '.join(invalid_files)}"
            }), 400

        # Parse all files
        import_handler = ExcelImportHandler()
        all_records = []
        parse_errors = []

        for file in files:
            try:
                file_bytes = file.read()
                records = import_handler.parse_excel_from_bytes(
                    file_bytes,
                    file.filename
                )
                all_records.extend(records)

            except Exception as e:
                parse_errors.append(f"{file.filename}: {str(e)}")
                logger.error(f"File parse error {file.filename}: {e}")

        parse_errors.extend(import_handler.errors)

        if not all_records:
            return jsonify({
                'error': 'No valid records found in files',
                'parse_errors': parse_errors
            }), 400

        # Map category names to category_ids
        categories = {cat['category_name']: cat['category_id'] for cat in db.get_all_categories()}

        for record in all_records:
            cat_name = record['category_name']
            if cat_name in categories:
                record['category_id'] = categories[cat_name]

        # Bulk insert into database
        filename = f"bulk_import_{len(files)}_files_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        result = db.bulk_insert_daily_mix(all_records, filename, location_id)

        return jsonify({
            'success': True,
            'import_id': result['import_id'],
            'imported_count': result['imported_count'],
            'error_count': result['error_count'],
            'parse_errors': parse_errors,
            'message': f"Imported {result['imported_count']} records from {len(files)} files"
        }), 200

    except Exception as e:
        logger.error(f"Bulk upload error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/product-mix/upload-status/<int:import_id>')
def upload_status(import_id: int):
    """Get status of an import"""
    try:
        details = db.get_import_details(import_id)

        if not details:
            return jsonify({'error': 'Import not found'}), 404

        history = ImportHistory.from_db_row(details)

        return jsonify({
            'import_id': history.import_id,
            'filename': history.filename,
            'import_date': history.import_date,
            'imported_count': history.num_records_imported,
            'error_count': history.num_errors,
            'success_rate': history.success_rate,
            'errors': details.get('error_details', [])
        }), 200

    except Exception as e:
        logger.error(f"Status check error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/product-mix/import-history')
def import_history():
    """Get import history"""
    try:
        limit = request.args.get('limit', 50, type=int)
        history = db.get_import_history(limit=limit)

        formatted_history = [ImportHistory.from_db_row(r).__dict__ for r in history]

        return jsonify({
            'import_history': formatted_history,
            'total': len(formatted_history)
        }), 200

    except Exception as e:
        logger.error(f"Import history error: {e}")
        return jsonify({'error': str(e)}), 500


# ============================================================================
# QUERY ROUTES
# ============================================================================

@app.route('/api/product-mix/products')
def get_products():
    """Get all products with filters"""
    try:
        category_id = request.args.get('category_id', type=int)
        active_only = request.args.get('active_only', 'true').lower() == 'true'

        if category_id:
            products = db.get_products_by_category(category_id, active_only=active_only)
        else:
            # Get all products across all categories
            all_products = []
            for cat in db.get_all_categories():
                prods = db.get_products_by_category(cat['category_id'], active_only=active_only)
                all_products.extend(prods)
            products = all_products

        return jsonify({'products': products}), 200

    except Exception as e:
        logger.error(f"Get products error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/product-mix/daily/<date>')
def daily_snapshot(date: str):
    """Get all products for a specific date"""
    try:
        location_id = request.args.get('location_id')

        # Validate date format
        try:
            datetime.strptime(date, '%Y-%m-%d')
        except ValueError:
            return jsonify({'error': 'Invalid date format (use YYYY-MM-DD)'}), 400

        snapshot = db.get_daily_snapshot(date, location_id)

        return jsonify({
            'date': date,
            'products': snapshot,
            'total_records': len(snapshot)
        }), 200

    except Exception as e:
        logger.error(f"Daily snapshot error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/product-mix/product/<int:product_id>/history')
def product_history(product_id: int):
    """Get product history for a date range"""
    try:
        days_back = request.args.get('days', 30, type=int)
        location_id = request.args.get('location_id')

        start_date, end_date = get_date_range(days_back)

        history = db.get_product_movement(product_id, start_date, end_date, location_id)

        return jsonify({
            'product_id': product_id,
            'date_range': {'start': start_date, 'end': end_date},
            'records': history,
            'total_records': len(history)
        }), 200

    except Exception as e:
        logger.error(f"Product history error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/api/product-mix/category/<int:category_id>/trends')
def category_trends(category_id: int):
    """Get category analytics/trends"""
    try:
        days_back = request.args.get('days', 30, type=int)
        location_id = request.args.get('location_id')

        start_date, end_date = get_date_range(days_back)

        summary = db.get_category_summary(category_id, start_date, end_date, location_id)

        if not summary:
            return jsonify({'error': 'No data found for category'}), 404

        return jsonify({
            'category_id': category_id,
            'date_range': {'start': start_date, 'end': end_date},
            'summary': dict(summary)
        }), 200

    except Exception as e:
        logger.error(f"Category trends error: {e}")
        return jsonify({'error': str(e)}), 500


# ============================================================================
# ANALYTICS/TRENDING ROUTES
# ============================================================================

@app.route('/api/product-mix/trending')
def trending_products():
    """Get top trending products"""
    try:
        days_back = request.args.get('days', 30, type=int)
        limit = request.args.get('limit', 10, type=int)
        location_id = request.args.get('location_id')

        start_date, end_date = get_date_range(days_back)

        trending = db.get_trending_products(start_date, end_date, limit, location_id)

        return jsonify({
            'trending_products': trending,
            'date_range': {'start': start_date, 'end': end_date},
            'total': len(trending)
        }), 200

    except Exception as e:
        logger.error(f"Trending error: {e}")
        return jsonify({'error': str(e)}), 500


@app.route('/trends')
def trends_page():
    """Trends/analytics page"""
    try:
        start_date, end_date = get_date_range(30)
        trending = db.get_trending_products(start_date, end_date, limit=10)

        context = {
            'trending_products': trending,
            'date_range': f"{start_date} to {end_date}"
        }

        return render_template('trends.html', **context)

    except Exception as e:
        logger.error(f"Trends page error: {e}")
        return render_template('error.html', error=str(e)), 500


# ============================================================================
# PRODUCT DETAIL ROUTES
# ============================================================================

@app.route('/product/<int:product_id>')
def product_detail(product_id: int):
    """Product detail page with history"""
    try:
        days_back = request.args.get('days', 30, type=int)
        start_date, end_date = get_date_range(days_back)

        history = db.get_product_movement(product_id, start_date, end_date)

        if not history:
            return render_template('error.html', error='Product not found or no data'), 404

        # Calculate statistics
        quantities = [h['quantity_sold'] for h in history]
        revenues = [h['revenue'] for h in history if h['revenue']]

        stats = {
            'total_qty': sum(quantities),
            'avg_qty': sum(quantities) / len(quantities) if quantities else 0,
            'total_revenue': sum(revenues) if revenues else 0,
            'sales_days': len(history)
        }

        context = {
            'product_id': product_id,
            'history': history,
            'stats': stats,
            'date_range': f"{start_date} to {end_date}"
        }

        return render_template('product_detail.html', **context)

    except Exception as e:
        logger.error(f"Product detail error: {e}")
        return render_template('error.html', error=str(e)), 500


# ============================================================================
# ERROR HANDLERS
# ============================================================================

@app.errorhandler(404)
def not_found(error):
    return render_template('error.html', error='Page not found'), 404


@app.errorhandler(500)
def server_error(error):
    return render_template('error.html', error='Server error'), 500


if __name__ == '__main__':
    logger.info("Starting Product Mix Web Application")
    logger.info(f"Database: {db.db_path}")
    app.run(debug=True, host='0.0.0.0', port=5000)
