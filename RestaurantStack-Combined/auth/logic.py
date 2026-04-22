"""
Authentication logic module for RestaurantStack-Combined app.
Handles user login, registration, password hashing, and account lockout.
"""

import logging
import hashlib
import os
import hmac
from datetime import datetime, timedelta
from typing import Optional, Dict, Tuple
from core.database import get_db
from core.utils import generate_id, validate_email, validate_username

logger = logging.getLogger(__name__)

# Constants
PBKDF2_ITERATIONS = 100000
PBKDF2_HASH_NAME = 'sha256'
PBKDF2_SALT_LENGTH = 32
MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_DURATION_MINUTES = 15


def hash_password(password: str, salt: bytes = None) -> Tuple[str, str]:
    """
    Hash password using PBKDF2.
    
    Args:
        password: Plain text password
        salt: Optional salt bytes (generated if not provided)
        
    Returns:
        Tuple of (password_hash, salt) as hex strings
    """
    if salt is None:
        salt = os.urandom(PBKDF2_SALT_LENGTH)
    else:
        salt = bytes.fromhex(salt)
    
    # PBKDF2 hashing
    pwd_hash = hashlib.pbkdf2_hmac(
        PBKDF2_HASH_NAME,
        password.encode('utf-8'),
        salt,
        PBKDF2_ITERATIONS
    )
    
    return pwd_hash.hex(), salt.hex()


def verify_password(password: str, password_hash: str, salt: str) -> bool:
    """
    Verify password against stored hash.
    
    Args:
        password: Plain text password to verify
        password_hash: Stored password hash
        salt: Stored salt
        
    Returns:
        True if password matches, False otherwise
    """
    try:
        computed_hash, _ = hash_password(password, salt)
        # Use constant-time comparison to prevent timing attacks
        return hmac.compare_digest(computed_hash, password_hash)
    except Exception as e:
        logger.error(f"Password verification error: {e}")
        return False


def register_user(username: str, email: str, password: str, 
                  company_name: str = None) -> Tuple[bool, str, Optional[Dict]]:
    """
    Register a new user.
    
    Args:
        username: Desired username
        email: Email address
        password: Plain text password
        company_name: Optional company name to create/join
        
    Returns:
        Tuple of (success: bool, message: str, user_data: dict or None)
    """
    db = get_db()
    
    # Validate inputs
    if not validate_username(username):
        return False, "Invalid username (3-20 chars, alphanumeric/underscore/dash only)", None
    
    if not validate_email(email):
        return False, "Invalid email format", None
    
    if len(password) < 8:
        return False, "Password must be at least 8 characters", None
    
    try:
        # Check if username exists
        existing = db.execute(
            "SELECT id FROM users WHERE username = ? COLLATE NOCASE",
            (username,),
            fetch=True
        )
        if existing:
            return False, "Username already exists", None
        
        # Check if email exists
        existing = db.execute(
            "SELECT id FROM users WHERE email = ? COLLATE NOCASE",
            (email,),
            fetch=True
        )
        if existing:
            return False, "Email already registered", None
        
        # Hash password
        pwd_hash, salt = hash_password(password)
        
        # Create user
        user_id = generate_id()
        db.execute(
            """INSERT INTO users (id, username, email, password_hash, password_salt)
               VALUES (?, ?, ?, ?, ?)""",
            (user_id, username, email, pwd_hash, salt)
        )
        
        logger.info(f"User registered: {username} ({user_id})")
        
        return True, "Registration successful", {
            'id': user_id,
            'username': username,
            'email': email
        }
    
    except Exception as e:
        logger.error(f"Registration error: {e}")
        return False, "Registration failed. Please try again.", None


def login_user(username: str, password: str) -> Tuple[bool, str, Optional[Dict]]:
    """
    Authenticate user with username and password.
    
    Args:
        username: Username
        password: Plain text password
        
    Returns:
        Tuple of (success: bool, message: str, user_data: dict or None)
    """
    db = get_db()
    
    try:
        # Look up user
        row = db.execute(
            "SELECT * FROM users WHERE username = ? COLLATE NOCASE",
            (username,),
            fetch=True
        )
        
        if not row:
            logger.warning(f"Login failed: user not found ({username})")
            return False, "Invalid username or password", None
        
        user = dict(row)
        
        # Check if account is locked
        if user['account_locked_until']:
            locked_until = datetime.fromisoformat(user['account_locked_until'])
            if datetime.utcnow() < locked_until:
                remaining = (locked_until - datetime.utcnow()).total_seconds() / 60
                return False, f"Account locked. Try again in {int(remaining)} minutes", None
            else:
                # Unlock account
                db.execute(
                    "UPDATE users SET account_locked_until = NULL, failed_login_attempts = 0 WHERE id = ?",
                    (user['id'],)
                )
        
        # Check if account is active
        if not user['is_active']:
            return False, "Account is inactive", None
        
        # Verify password
        if not verify_password(password, user['password_hash'], user['password_salt']):
            # Increment failed attempts
            failed_count = (user['failed_login_attempts'] or 0) + 1
            
            if failed_count >= MAX_LOGIN_ATTEMPTS:
                # Lock account
                locked_until = datetime.utcnow() + timedelta(minutes=LOCKOUT_DURATION_MINUTES)
                db.execute(
                    "UPDATE users SET failed_login_attempts = ?, account_locked_until = ? WHERE id = ?",
                    (failed_count, locked_until.isoformat(), user['id'])
                )
                logger.warning(f"Account locked due to failed login attempts: {username}")
                return False, f"Too many failed attempts. Account locked for {LOCKOUT_DURATION_MINUTES} minutes", None
            else:
                # Update failed count
                db.execute(
                    "UPDATE users SET failed_login_attempts = ? WHERE id = ?",
                    (failed_count, user['id'])
                )
                remaining = MAX_LOGIN_ATTEMPTS - failed_count
                return False, f"Invalid password ({remaining} attempts remaining)", None
        
        # Reset failed attempts on successful login
        db.execute(
            "UPDATE users SET failed_login_attempts = 0, account_locked_until = NULL WHERE id = ?",
            (user['id'],)
        )
        
        logger.info(f"User logged in: {username} ({user['id']})")
        
        return True, "Login successful", {
            'id': user['id'],
            'username': user['username'],
            'email': user['email']
        }
    
    except Exception as e:
        logger.error(f"Login error: {e}")
        return False, "Login failed. Please try again.", None


def get_user_companies(user_id: str) -> list:
    """
    Get all companies a user has access to.
    
    Args:
        user_id: User ID
        
    Returns:
        List of company dictionaries
    """
    db = get_db()
    
    try:
        rows = db.execute(
            """SELECT c.id, c.name, c.address, uc.role, uc.permissions
               FROM companies c
               JOIN user_companies uc ON c.id = uc.company_id
               WHERE uc.user_id = ? AND c.is_active = 1
               ORDER BY c.name""",
            (user_id,),
            fetch='all'
        )
        
        return [dict(row) for row in rows] if rows else []
    
    except Exception as e:
        logger.error(f"Failed to get user companies: {e}")
        return []


def create_company(name: str, user_id: str, address: str = "", 
                   phone: str = "", email: str = "") -> Tuple[bool, str, Optional[str]]:
    """
    Create a new company with the user as owner.
    
    Args:
        name: Company name
        user_id: Owner user ID
        address: Address
        phone: Phone number
        email: Email
        
    Returns:
        Tuple of (success: bool, message: str, company_id: str or None)
    """
    db = get_db()
    
    try:
        # Check if company name exists
        existing = db.execute(
            "SELECT id FROM companies WHERE name = ? COLLATE NOCASE",
            (name,),
            fetch=True
        )
        if existing:
            return False, "Company name already exists", None
        
        # Create company
        company_id = generate_id()
        db.execute(
            """INSERT INTO companies (id, name, address, phone, email)
               VALUES (?, ?, ?, ?, ?)""",
            (company_id, name, address, phone, email)
        )
        
        # Add user as business_admin
        db.execute(
            """INSERT INTO user_companies (user_id, company_id, role, permissions)
               VALUES (?, ?, ?, ?)""",
            (user_id, company_id, 'business_admin', '{"admin":true}')
        )
        
        logger.info(f"Company created: {name} ({company_id}) by user {user_id}")
        return True, "Company created successfully", company_id
    
    except Exception as e:
        logger.error(f"Failed to create company: {e}")
        return False, "Company creation failed", None


def select_company(user_id: str, company_id: str) -> Tuple[bool, str, Optional[Dict]]:
    """
    Select/switch to a company for the current session.
    
    Args:
        user_id: User ID
        company_id: Company ID to select
        
    Returns:
        Tuple of (success: bool, message: str, company_data: dict or None)
    """
    db = get_db()
    
    try:
        # Verify user has access to company
        user_company = db.execute(
            """SELECT uc.*, c.name
               FROM user_companies uc
               JOIN companies c ON c.id = uc.company_id
               WHERE uc.user_id = ? AND uc.company_id = ? AND c.is_active = 1""",
            (user_id, company_id),
            fetch=True
        )
        
        if not user_company:
            return False, "Access denied to this company", None
        
        data = dict(user_company)
        
        logger.info(f"User {user_id} selected company {company_id}")
        
        return True, "Company selected", {
            'company_id': company_id,
            'company_name': data['name'],
            'role': data['role'],
            'permissions': data['permissions']
        }
    
    except Exception as e:
        logger.error(f"Failed to select company: {e}")
        return False, "Company selection failed", None
