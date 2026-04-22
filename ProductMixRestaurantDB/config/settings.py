"""
Configuration settings for ProductMixRestaurantDB

This file handles all configuration for the system.
Use environment variables to override defaults for different environments.
"""

import os
from pathlib import Path
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# System paths
PROJECT_ROOT = Path(__file__).parent
DATA_DIR = Path(os.getenv('DATA_DIR', PROJECT_ROOT / 'data'))
BACKUP_DIR = Path(os.getenv('BACKUP_DIR', DATA_DIR / 'backups'))
LOGS_DIR = Path(os.getenv('LOGS_DIR', PROJECT_ROOT / 'logs'))

# Create directories if they don't exist
DATA_DIR.mkdir(exist_ok=True)
BACKUP_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)

# Master Database Configuration
MASTER_DB_TYPE = os.getenv('MASTER_DB_TYPE', 'postgresql')
MASTER_DB_HOST = os.getenv('MASTER_DB_HOST', 'localhost')
MASTER_DB_PORT = int(os.getenv('MASTER_DB_PORT', '5432'))
MASTER_DB_NAME = os.getenv('MASTER_DB_NAME', 'restaurant_master')
MASTER_DB_USERNAME = os.getenv('MASTER_DB_USERNAME', 'postgres')
MASTER_DB_PASSWORD = os.getenv('MASTER_DB_PASSWORD', '')

# Build master database URL
if MASTER_DB_TYPE == 'postgresql':
    MASTER_DB_URL = f"postgresql://{MASTER_DB_USERNAME}:{MASTER_DB_PASSWORD}@{MASTER_DB_HOST}:{MASTER_DB_PORT}/{MASTER_DB_NAME}"
elif MASTER_DB_TYPE == 'sqlite':
    MASTER_DB_URL = f"sqlite:///{DATA_DIR / 'master.db'}"
else:
    MASTER_DB_URL = os.getenv('MASTER_DB_URL', f"postgresql://postgres:@localhost/restaurant_master")

# Restaurant Database Configuration (defaults for new restaurants)
RESTAURANT_DB_TYPE = os.getenv('RESTAURANT_DB_TYPE', 'postgresql')
RESTAURANT_DB_HOST = os.getenv('RESTAURANT_DB_HOST', 'localhost')
RESTAURANT_DB_PORT = int(os.getenv('RESTAURANT_DB_PORT', '5432'))
RESTAURANT_DB_USERNAME = os.getenv('RESTAURANT_DB_USERNAME', 'postgres')
RESTAURANT_DB_PASSWORD = os.getenv('RESTAURANT_DB_PASSWORD', '')

# Web Application Configuration
FLASK_ENV = os.getenv('FLASK_ENV', 'development')
FLASK_DEBUG = os.getenv('FLASK_DEBUG', 'True').lower() == 'true'
FLASK_HOST = os.getenv('FLASK_HOST', '0.0.0.0')
FLASK_PORT = int(os.getenv('FLASK_PORT', '5000'))
SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')

# Logging Configuration
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
LOG_FORMAT = os.getenv('LOG_FORMAT', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')

# Product Categories (Pre-configured)
PRODUCT_CATEGORIES = {
    "Chicken Wings": {
        "case_quantity": 250,
        "is_weight_based": False
    },
    "Beef Cutlets": {
        "case_quantity": 28,
        "is_weight_based": False
    },
    "Chicken Boneless": {
        "case_quantity": 40,
        "is_weight_based": True,
        "oz_per_piece": 1.3
    },
    "Chicken Breast 6oz": {
        "case_quantity": 53,
        "is_weight_based": False
    },
    "Burger Patties": {
        "case_quantity": 40,
        "is_weight_based": True,
        "oz_per_piece": 5.28
    },
    "Ribeye Roll": {
        "case_quantity": 70,
        "is_weight_based": True,
        "oz_per_piece": 8
    },
    "Shrimp 41 - 50 (Small)": {
        "case_quantity": 460,
        "is_weight_based": False
    },
    "Shrimp 16 - 20 (Large)": {
        "case_quantity": 180,
        "is_weight_based": False
    },
    "Catfish": {
        "case_quantity": 48,
        "is_weight_based": False
    },
    "Philly Beef": {
        "case_quantity": 40,
        "is_weight_based": False
    },
    "40ct Baked Potatoes": {
        "case_quantity": 40,
        "is_weight_based": False
    },
    "Hot Dogs": {
        "case_quantity": 50,
        "is_weight_based": False
    },
}

# API Configuration
API_MAX_UPLOAD_SIZE = int(os.getenv('API_MAX_UPLOAD_SIZE', 500 * 1024 * 1024))  # 500MB
API_TIMEOUT = int(os.getenv('API_TIMEOUT', 300))  # 5 minutes

# Backup Configuration
BACKUP_ENABLED = os.getenv('BACKUP_ENABLED', 'true').lower() == 'true'
BACKUP_INTERVAL_DAYS = int(os.getenv('BACKUP_INTERVAL_DAYS', '7'))
BACKUP_RETENTION_DAYS = int(os.getenv('BACKUP_RETENTION_DAYS', '30'))

# Print configuration summary (for debugging)
if __name__ == "__main__":
    print("\nProductMixRestaurantDB Configuration")
    print("=" * 60)
    print(f"\nPaths:")
    print(f"  PROJECT_ROOT: {PROJECT_ROOT}")
    print(f"  DATA_DIR: {DATA_DIR}")
    print(f"  BACKUP_DIR: {BACKUP_DIR}")
    print(f"  LOGS_DIR: {LOGS_DIR}")

    print(f"\nMaster Database:")
    print(f"  Type: {MASTER_DB_TYPE}")
    print(f"  Host: {MASTER_DB_HOST}")
    print(f"  Port: {MASTER_DB_PORT}")
    print(f"  Database: {MASTER_DB_NAME}")

    print(f"\nRestaurant Databases (defaults):")
    print(f"  Type: {RESTAURANT_DB_TYPE}")
    print(f"  Host: {RESTAURANT_DB_HOST}")
    print(f"  Port: {RESTAURANT_DB_PORT}")

    print(f"\nWeb Application:")
    print(f"  Flask ENV: {FLASK_ENV}")
    print(f"  Debug: {FLASK_DEBUG}")
    print(f"  Host: {FLASK_HOST}")
    print(f"  Port: {FLASK_PORT}")

    print(f"\nBackup Configuration:")
    print(f"  Enabled: {BACKUP_ENABLED}")
    print(f"  Interval: {BACKUP_INTERVAL_DAYS} days")
    print(f"  Retention: {BACKUP_RETENTION_DAYS} days")
