"""
Configuration module for RestaurantStack-Combined app.
Centralized configuration for Flask app, database, sessions, and security.
"""

import os
import secrets
from pathlib import Path
from datetime import timedelta


class Config:
    """Base configuration."""
    
    # Flask
    FLASK_ENV = os.environ.get('FLASK_ENV', 'development')
    DEBUG = FLASK_ENV == 'development'
    TESTING = False
    
    # Secret key for session management
    SECRET_KEY = os.environ.get('SECRET_KEY', secrets.token_hex(32))
    
    # Session configuration
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_REFRESH_EACH_REQUEST = True
    SESSION_COOKIE_SECURE = not DEBUG  # HTTPS only in production
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_NAME = 'restaurantstack_session'
    
    # Database
    DATABASE_PATH = os.environ.get(
        'DATABASE_PATH',
        str(Path.home() / "Documents" / "RestaurantStack-Combined" / "app.db")
    )
    
    # Company data storage (for file-based backups, CSVs, etc)
    COMPANY_DATA_DIR = os.environ.get(
        'COMPANY_DATA_DIR',
        str(Path.home() / "Documents" / "RestaurantStack-Combined" / "company_data")
    )
    
    # Logs directory
    LOGS_DIR = os.environ.get(
        'LOGS_DIR',
        str(Path.home() / "Documents" / "RestaurantStack-Combined" / "logs")
    )
    
    # Security
    SESSION_TIMEOUT_MINUTES = 30
    MAX_SESSION_HOURS = 8
    MAX_LOGIN_ATTEMPTS = 5
    LOCKOUT_DURATION_MINUTES = 15
    
    # Rate limiting
    RATELIMIT_STORAGE_URL = os.environ.get('RATELIMIT_STORAGE_URL', 'memory://')
    
    # File uploads
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16MB max upload
    UPLOAD_FOLDER = os.environ.get(
        'UPLOAD_FOLDER',
        str(Path.home() / "Documents" / "RestaurantStack-Combined" / "uploads")
    )
    ALLOWED_EXTENSIONS = {'pdf', 'xlsx', 'xls', 'csv', 'txt', 'json', 'png', 'jpg', 'jpeg', 'gif'}
    
    # Email (optional, for future use)
    MAIL_SERVER = os.environ.get('MAIL_SERVER')
    MAIL_PORT = int(os.environ.get('MAIL_PORT', 587))
    MAIL_USE_TLS = os.environ.get('MAIL_USE_TLS', True)
    MAIL_USERNAME = os.environ.get('MAIL_USERNAME')
    MAIL_PASSWORD = os.environ.get('MAIL_PASSWORD')
    
    # Templates
    TEMPLATES_FOLDER = 'templates'
    STATIC_FOLDER = 'static'
    
    # Pagination
    ITEMS_PER_PAGE = 20
    
    # JSON
    JSON_SORT_KEYS = False


class DevelopmentConfig(Config):
    """Development environment configuration."""
    FLASK_ENV = 'development'
    DEBUG = True
    TESTING = False
    SESSION_COOKIE_SECURE = False


class ProductionConfig(Config):
    """Production environment configuration."""
    FLASK_ENV = 'production'
    DEBUG = False
    TESTING = False
    SESSION_COOKIE_SECURE = True


class TestingConfig(Config):
    """Testing environment configuration."""
    FLASK_ENV = 'testing'
    DEBUG = True
    TESTING = True
    DATABASE_PATH = ':memory:'  # Use in-memory database for tests
    SESSION_COOKIE_SECURE = False


# Configuration dictionary
config = {
    'development': DevelopmentConfig,
    'production': ProductionConfig,
    'testing': TestingConfig,
    'default': DevelopmentConfig
}


def get_config():
    """Get current configuration based on FLASK_ENV."""
    env = os.environ.get('FLASK_ENV', 'development')
    return config.get(env, config['default'])


# Ensure required directories exist
def ensure_directories():
    """Create required directories if they don't exist."""
    cfg = get_config()
    
    dirs_to_create = [
        Path(cfg.DATABASE_PATH).parent,
        Path(cfg.COMPANY_DATA_DIR),
        Path(cfg.LOGS_DIR),
        Path(cfg.UPLOAD_FOLDER),
    ]
    
    for dir_path in dirs_to_create:
        dir_path.mkdir(parents=True, exist_ok=True)
