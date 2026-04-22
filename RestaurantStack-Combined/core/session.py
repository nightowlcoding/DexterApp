"""
Session management module for RestaurantStack-Combined app.
Handles session creation, validation, timeout enforcement.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional, Dict
from core.database import get_db
from core.utils import generate_id

logger = logging.getLogger(__name__)

# Session timeout constants
SESSION_TIMEOUT_MINUTES = 30  # Inactivity timeout
MAX_SESSION_HOURS = 8  # Maximum session duration


def create_session(user_id: str, company_id: str, ip_address: str = "", 
                  user_agent: str = "") -> str:
    """
    Create a new session for user.
    
    Args:
        user_id: User ID
        company_id: Company ID
        ip_address: Client IP address
        user_agent: Client user agent
        
    Returns:
        Session token
    """
    db = get_db()
    
    try:
        session_id = generate_id()
        token = generate_id()
        
        now = datetime.utcnow()
        expires_at = now + timedelta(hours=MAX_SESSION_HOURS)
        
        db.execute(
            """INSERT INTO sessions 
               (id, user_id, company_id, token, created_at, last_activity, expires_at, ip_address, user_agent)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (session_id, user_id, company_id, token, now.isoformat(), now.isoformat(), 
             expires_at.isoformat(), ip_address, user_agent)
        )
        
        logger.info(f"Session created: {session_id} for user {user_id}")
        return token
    
    except Exception as e:
        logger.error(f"Failed to create session: {e}")
        raise


def validate_session(token: str) -> Optional[Dict]:
    """
    Validate session token and return session data if valid.
    
    Args:
        token: Session token
        
    Returns:
        Session data dict if valid, None otherwise
    """
    db = get_db()
    
    try:
        row = db.execute(
            "SELECT * FROM sessions WHERE token = ? AND is_active = 1",
            (token,),
            fetch=True
        )
        
        if not row:
            return None
        
        session_data = dict(row)
        
        # Check if session has expired (max duration)
        created_at = datetime.fromisoformat(session_data['created_at'])
        if datetime.utcnow() - created_at > timedelta(hours=MAX_SESSION_HOURS):
            logger.info(f"Session expired (max duration): {token}")
            db.execute("UPDATE sessions SET is_active = 0 WHERE token = ?", (token,))
            return None
        
        # Check if session is inactive
        last_activity = datetime.fromisoformat(session_data['last_activity'])
        if datetime.utcnow() - last_activity > timedelta(minutes=SESSION_TIMEOUT_MINUTES):
            logger.info(f"Session expired (inactivity): {token}")
            db.execute("UPDATE sessions SET is_active = 0 WHERE token = ?", (token,))
            return None
        
        return session_data
    
    except Exception as e:
        logger.error(f"Session validation error: {e}")
        return None


def update_session_activity(token: str) -> bool:
    """
    Update session last activity time.
    
    Args:
        token: Session token
        
    Returns:
        True if updated, False otherwise
    """
    db = get_db()
    
    try:
        now = datetime.utcnow()
        db.execute(
            "UPDATE sessions SET last_activity = ? WHERE token = ?",
            (now.isoformat(), token)
        )
        return True
    except Exception as e:
        logger.error(f"Failed to update session activity: {e}")
        return False


def invalidate_session(token: str) -> bool:
    """
    Invalidate/logout a session.
    
    Args:
        token: Session token
        
    Returns:
        True if invalidated, False otherwise
    """
    db = get_db()
    
    try:
        db.execute(
            "UPDATE sessions SET is_active = 0 WHERE token = ?",
            (token,)
        )
        logger.info(f"Session invalidated: {token}")
        return True
    except Exception as e:
        logger.error(f"Failed to invalidate session: {e}")
        return False


def get_user_from_token(token: str) -> Optional[Dict]:
    """
    Get user data from session token.
    
    Args:
        token: Session token
        
    Returns:
        User data dict if valid, None otherwise
    """
    db = get_db()
    
    try:
        row = db.execute(
            """SELECT u.id, u.username, u.email, s.user_id, s.company_id, uc.role
               FROM sessions s
               JOIN users u ON s.user_id = u.id
               JOIN user_companies uc ON (u.id = uc.user_id AND s.company_id = uc.company_id)
               WHERE s.token = ? AND s.is_active = 1""",
            (token,),
            fetch=True
        )
        
        if not row:
            return None
        
        return dict(row)
    
    except Exception as e:
        logger.error(f"Failed to get user from token: {e}")
        return None


def cleanup_expired_sessions() -> int:
    """
    Clean up expired sessions from database.
    
    Returns:
        Number of sessions cleaned up
    """
    db = get_db()
    
    try:
        # Mark sessions as inactive if expired
        cutoff_time = (datetime.utcnow() - timedelta(hours=MAX_SESSION_HOURS)).isoformat()
        
        result = db.execute(
            """UPDATE sessions SET is_active = 0 
               WHERE created_at < ? AND is_active = 1""",
            (cutoff_time,)
        )
        
        logger.info(f"Cleaned up {result} expired sessions")
        return result
    
    except Exception as e:
        logger.error(f"Failed to cleanup sessions: {e}")
        return 0


def get_session_info(token: str) -> Optional[Dict]:
    """
    Get detailed session information.
    
    Args:
        token: Session token
        
    Returns:
        Session info dict or None
    """
    session_data = validate_session(token)
    
    if not session_data:
        return None
    
    created_at = datetime.fromisoformat(session_data['created_at'])
    last_activity = datetime.fromisoformat(session_data['last_activity'])
    expires_at = datetime.fromisoformat(session_data['expires_at'])
    
    return {
        'session_id': session_data['id'],
        'user_id': session_data['user_id'],
        'company_id': session_data['company_id'],
        'created_at': created_at,
        'last_activity': last_activity,
        'expires_at': expires_at,
        'ip_address': session_data['ip_address'],
        'is_active': bool(session_data['is_active']),
        'inactivity_timeout_minutes': SESSION_TIMEOUT_MINUTES,
        'max_session_hours': MAX_SESSION_HOURS,
        'time_until_timeout': (last_activity + timedelta(minutes=SESSION_TIMEOUT_MINUTES) - datetime.utcnow()).total_seconds() / 60,
        'time_until_expiry': (expires_at - datetime.utcnow()).total_seconds() / 60,
    }
