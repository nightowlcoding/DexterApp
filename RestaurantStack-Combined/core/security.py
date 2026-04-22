"""
Security module for RestaurantStack-Combined app.
Handles authentication, role-based access control, and company isolation.
"""

import logging
from functools import wraps
from flask import session, request, jsonify, abort
from typing import Optional, Callable, Any

logger = logging.getLogger(__name__)


def require_login(f: Callable) -> Callable:
    """
    Decorator to require user login.
    Checks for valid session token.
    
    Args:
        f: Flask route function
        
    Returns:
        Decorated function
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user_id = session.get('user_id')
        company_id = session.get('company_id')
        
        if not user_id or not company_id:
            if request.is_json or 'application/json' in request.headers.get('Accept', ''):
                return jsonify({'error': 'Unauthorized'}), 401
            return abort(401)
        
        return f(*args, **kwargs)
    
    return decorated_function


def require_role(required_roles):
    """
    Decorator to require specific user role.
    
    Args:
        required_roles: String or list of required roles
        
    Returns:
        Decorator function
    """
    if isinstance(required_roles, str):
        required_roles = [required_roles]
    
    def decorator(f: Callable) -> Callable:
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user_role = session.get('role')
            
            if user_role not in required_roles:
                if request.is_json or 'application/json' in request.headers.get('Accept', ''):
                    return jsonify({'error': 'Forbidden'}), 403
                return abort(403)
            
            return f(*args, **kwargs)
        
        return decorated_function
    
    return decorator


def require_company_access(f: Callable) -> Callable:
    """
    Decorator to verify user has access to requested company.
    Checks company_id in session matches route parameter.
    
    Args:
        f: Flask route function
        
    Returns:
        Decorated function
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        session_company_id = session.get('company_id')
        route_company_id = kwargs.get('company_id') or request.args.get('company_id')
        
        if route_company_id and session_company_id != route_company_id:
            if request.is_json or 'application/json' in request.headers.get('Accept', ''):
                return jsonify({'error': 'Forbidden - company access denied'}), 403
            return abort(403)
        
        return f(*args, **kwargs)
    
    return decorated_function


def verify_session_active(session_dict: dict) -> bool:
    """
    Verify if session is still active.
    Checks expiration time and activity timeout.
    
    Args:
        session_dict: Session dictionary from database
        
    Returns:
        True if session is active, False otherwise
    """
    from datetime import datetime, timedelta
    
    if not session_dict:
        return False
    
    expires_at = session_dict.get('expires_at')
    if expires_at:
        try:
            expires = datetime.fromisoformat(expires_at)
            if datetime.utcnow() > expires:
                return False
        except (ValueError, TypeError):
            return False
    
    last_activity = session_dict.get('last_activity')
    if last_activity:
        try:
            last = datetime.fromisoformat(last_activity)
            # 30-minute inactivity timeout
            if datetime.utcnow() - last > timedelta(minutes=30):
                return False
        except (ValueError, TypeError):
            return False
    
    return True


def get_current_user() -> Optional[dict]:
    """
    Get current authenticated user from session.
    
    Returns:
        User session data or None
    """
    user_id = session.get('user_id')
    if not user_id:
        return None
    
    return {
        'user_id': user_id,
        'username': session.get('username'),
        'email': session.get('email'),
        'company_id': session.get('company_id'),
        'role': session.get('role'),
    }


def get_client_ip() -> str:
    """
    Get client IP address from request.
    Respects X-Forwarded-For header for proxied requests.
    
    Returns:
        IP address string
    """
    if request.headers.get('X-Forwarded-For'):
        return request.headers.get('X-Forwarded-For').split(',')[0].strip()
    return request.remote_addr


def log_action(action: str, details: str = "", company_id: str = None, user_id: str = None):
    """
    Log an action to audit log.
    
    Args:
        action: Action name (e.g., 'login', 'create_product')
        details: Additional details
        company_id: Company ID (uses session if not provided)
        user_id: User ID (uses session if not provided)
    """
    from core.database import get_db
    
    if company_id is None:
        company_id = session.get('company_id')
    if user_id is None:
        user_id = session.get('user_id')
    
    if not company_id:
        logger.warning(f"Cannot log action '{action}': no company_id")
        return
    
    from core.utils import generate_id, safe_dumps_json
    
    try:
        db = get_db()
        db.execute(
            """INSERT INTO audit_log (id, company_id, user_id, action, details, ip_address)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (generate_id(), company_id, user_id, action, details, get_client_ip())
        )
        logger.info(f"Action logged: {action} (company={company_id}, user={user_id})")
    except Exception as e:
        logger.error(f"Failed to log action: {e}")
