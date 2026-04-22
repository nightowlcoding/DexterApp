-- Product Mix Restaurant Database Schema
-- Default template for new restaurant instances

-- Product Categories Table
CREATE TABLE IF NOT EXISTS product_categories (
    category_id SERIAL PRIMARY KEY,
    category_name VARCHAR(255) UNIQUE NOT NULL,
    case_quantity INTEGER NOT NULL,
    is_weight_based BOOLEAN DEFAULT FALSE,
    oz_per_piece DECIMAL(10, 2),
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_category_name (category_name)
);

-- Products Table
CREATE TABLE IF NOT EXISTS products (
    product_id SERIAL PRIMARY KEY,
    product_name VARCHAR(255) NOT NULL,
    category_id INTEGER NOT NULL REFERENCES product_categories(category_id),
    multiplier DECIMAL(10, 2) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(product_name, category_id),
    INDEX idx_category_id (category_id),
    INDEX idx_active (is_active)
);

-- Daily Product Mix Table (main data table)
CREATE TABLE IF NOT EXISTS daily_product_mix (
    mix_id BIGSERIAL PRIMARY KEY,
    date DATE NOT NULL,
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    category_id INTEGER NOT NULL REFERENCES product_categories(category_id),
    quantity_sold DECIMAL(12, 2) NOT NULL,
    revenue DECIMAL(12, 2),
    cost DECIMAL(12, 2),
    unit_price DECIMAL(10, 2),
    location_id VARCHAR(100),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(date, product_id, location_id),
    INDEX idx_date (date),
    INDEX idx_product_id (product_id),
    INDEX idx_category_id (category_id),
    INDEX idx_location_id (location_id),
    INDEX idx_date_product (date, product_id)
);

-- Import Runs Table (track uploads)
CREATE TABLE IF NOT EXISTS import_runs (
    import_id SERIAL PRIMARY KEY,
    import_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    filename VARCHAR(255) NOT NULL,
    num_records_imported INTEGER,
    num_errors INTEGER DEFAULT 0,
    error_details JSON,
    import_source VARCHAR(50) DEFAULT 'excel',
    uploaded_by VARCHAR(100),
    INDEX idx_import_date (import_date)
);

-- Product Trends Table (aggregated analytics)
CREATE TABLE IF NOT EXISTS product_trends (
    trend_id SERIAL PRIMARY KEY,
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    date DATE NOT NULL,
    total_quantity DECIMAL(12, 2),
    total_revenue DECIMAL(12, 2),
    avg_unit_price DECIMAL(10, 2),
    days_since_last_sale INTEGER,
    calculated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(product_id, date),
    INDEX idx_product_date (product_id, date)
);

-- Inventory Snapshots Table
CREATE TABLE IF NOT EXISTS inventory_snapshots (
    snapshot_id BIGSERIAL PRIMARY KEY,
    date DATE NOT NULL,
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity_on_hand DECIMAL(12, 2),
    location_id VARCHAR(100),
    snapshot_time TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_date_product (date, product_id),
    INDEX idx_location_date (location_id, date)
);

-- Users Table (for multi-user support)
CREATE TABLE IF NOT EXISTS users (
    user_id SERIAL PRIMARY KEY,
    username VARCHAR(100) UNIQUE NOT NULL,
    email VARCHAR(255) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(50) DEFAULT 'viewer',
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    last_login TIMESTAMP,
    INDEX idx_username (username)
);

-- Audit Log Table
CREATE TABLE IF NOT EXISTS audit_log (
    log_id BIGSERIAL PRIMARY KEY,
    user_id INTEGER REFERENCES users(user_id),
    action VARCHAR(100) NOT NULL,
    table_name VARCHAR(100),
    record_id VARCHAR(36),
    changes JSON,
    timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_timestamp (timestamp),
    INDEX idx_user_id (user_id)
);

-- Locations Table
CREATE TABLE IF NOT EXISTS locations (
    location_id VARCHAR(100) PRIMARY KEY,
    location_name VARCHAR(255) NOT NULL,
    address VARCHAR(255),
    city VARCHAR(100),
    state VARCHAR(50),
    zip_code VARCHAR(20),
    country VARCHAR(100),
    phone VARCHAR(20),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Settings/Configuration Table
CREATE TABLE IF NOT EXISTS settings (
    setting_id SERIAL PRIMARY KEY,
    setting_key VARCHAR(100) UNIQUE NOT NULL,
    setting_value TEXT,
    setting_type VARCHAR(50),
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- Create indexes for common queries
CREATE INDEX idx_daily_mix_revenue ON daily_product_mix(date, revenue);
CREATE INDEX idx_daily_mix_cost ON daily_product_mix(date, cost);
CREATE INDEX idx_product_trend_revenue ON product_trends(date, total_revenue);
