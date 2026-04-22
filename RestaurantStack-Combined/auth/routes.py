"""
Authentication routes for RestaurantStack-Combined app.
Handles login, registration, company selection, and logout.
"""

import logging
from flask import Blueprint, request, session, jsonify, render_template, redirect, url_for
from core.security import log_action, get_client_ip
from auth.logic import (
    login_user, register_user, get_user_companies, create_company, 
    select_company as select_company_logic
)
from core.session import create_session, invalidate_session

logger = logging.getLogger(__name__)

auth_bp = Blueprint('auth', __name__, url_prefix='/auth')


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    """Login route."""
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        
        if not username or not password:
            return jsonify({'error': 'Username and password required'}), 400
        
        success, message, user_data = login_user(username, password)
        
        if not success:
            logger.warning(f"Login failed for {username}: {message}")
            return jsonify({'error': message}), 401
        
        # User authenticated, now need to select company
        session['user_id'] = user_data['id']
        session['username'] = user_data['username']
        session['email'] = user_data['email']
        session['authenticated'] = True
        logger.info(f"Login successful: user={username}; awaiting company selection")
        
        # Redirect to company selection
        return redirect(url_for('auth.select_company'))
    
    return render_template('auth/login.html')


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """Registration route."""
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        email = request.form.get('email', '').strip()
        password = request.form.get('password', '')
        password_confirm = request.form.get('password_confirm', '')
        company_name = request.form.get('company_name', '').strip()
        
        # Validate inputs
        if not username or not email or not password:
            return jsonify({'error': 'Username, email, and password required'}), 400
        
        if password != password_confirm:
            return jsonify({'error': 'Passwords do not match'}), 400
        
        if not company_name:
            return jsonify({'error': 'Company name required'}), 400
        
        # Register user
        success, message, user_data = register_user(username, email, password)
        
        if not success:
            logger.warning(f"Registration failed: {message}")
            return jsonify({'error': message}), 400
        
        user_id = user_data['id']
        
        # Create company
        success, message, company_id = create_company(company_name, user_id)
        
        if not success:
            logger.warning(f"Company creation failed: {message}")
            # User created but company failed - cleanup?
            return jsonify({'error': 'Registration partial: user created but company failed'}), 400
        
        log_action('registration_successful', f"Username: {username}, Company: {company_name}", company_id, user_id)
        
        # Auto-login
        session['user_id'] = user_id
        session['username'] = username
        session['email'] = email
        session['company_id'] = company_id
        session['company_name'] = company_name
        session['authenticated'] = True
        
        # Create session in database
        token = create_session(user_id, company_id, get_client_ip(), request.headers.get('User-Agent', ''))
        session['token'] = token
        
        return redirect(url_for('index'))
    
    return render_template('auth/register.html')


@auth_bp.route('/select-company', methods=['GET', 'POST'])
def select_company():
    """Company selection route."""
    user_id = session.get('user_id')
    
    if not user_id:
        return redirect(url_for('auth.login'))
    
    companies = get_user_companies(user_id)

    if request.method == 'GET' and len(companies) == 1:
        company_id = companies[0]['id']
        success, message, company_data = select_company_logic(user_id, company_id)

        if success:
            session['company_id'] = company_id
            session['company_name'] = company_data['company_name']
            session['role'] = company_data['role']
            token = create_session(user_id, company_id, get_client_ip(), request.headers.get('User-Agent', ''))
            session['token'] = token
            log_action('company_selected', f"Company: {company_id}")
            return redirect(url_for('index'))
    
    if request.method == 'POST':
        company_id = request.form.get('company_id', '')
        
        if not company_id:
            return jsonify({'error': 'Company selection required'}), 400
        
        success, message, company_data = select_company_logic(user_id, company_id)
        
        if not success:
            return jsonify({'error': message}), 403
        
        # Update session
        session['company_id'] = company_id
        session['company_name'] = company_data['company_name']
        session['role'] = company_data['role']
        
        # Create session in database
        token = create_session(user_id, company_id, get_client_ip(), request.headers.get('User-Agent', ''))
        session['token'] = token
        
        log_action('company_selected', f"Company: {company_id}")
        
        return redirect(url_for('index'))
    
    return render_template('auth/select_company.html', companies=companies)


@auth_bp.route('/logout', methods=['POST'])
def logout():
    """Logout route."""
    token = session.get('token')
    
    if token:
        invalidate_session(token)
    
    log_action('logout', f"User: {session.get('username')}")
    
    session.clear()
    
    return redirect(url_for('auth.login'))


@auth_bp.route('/health', methods=['GET'])
def health():
    """Health check endpoint."""
    return jsonify({'status': 'ok'}), 200
