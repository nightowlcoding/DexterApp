"""
Main Flask application for RestaurantStack-Combined app.
Entry point for the web server.
"""

import logging
import logging.handlers
from pathlib import Path
from flask import Flask, render_template, session, request, send_from_directory, Response
from config import get_config, ensure_directories
from core.database import init_db, get_db
from core.session import update_session_activity, validate_session, get_user_from_token, cleanup_expired_sessions
from auth.routes import auth_bp
from inventory.routes import inventory_bp
from operations.routes import operations_bp
from admin.routes import admin_bp

# Setup logging
def setup_logging(app):
    """Configure logging for the application."""
    config = get_config()
    log_dir = Path(config.LOGS_DIR)
    log_dir.mkdir(parents=True, exist_ok=True)
    
    # File handler
    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / 'app.log',
        maxBytes=10485760,  # 10MB
        backupCount=10
    )
    file_handler.setFormatter(logging.Formatter(
        '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
    ))
    file_handler.setLevel(logging.INFO)
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter(
        '%(asctime)s %(levelname)s: %(message)s'
    ))
    console_handler.setLevel(logging.DEBUG if config.DEBUG else logging.INFO)
    
    # App logger
    app.logger.addHandler(file_handler)
    app.logger.addHandler(console_handler)
    app.logger.setLevel(logging.DEBUG if config.DEBUG else logging.INFO)
    
    # Module loggers
    for module_name in ['core', 'auth', 'inventory', 'operations', 'admin', 'api']:
        module_logger = logging.getLogger(module_name)
        module_logger.addHandler(file_handler)
        module_logger.addHandler(console_handler)
        module_logger.setLevel(logging.DEBUG if config.DEBUG else logging.INFO)


def create_app(config_name=None):
    """
    Create and configure Flask application.
    
    Args:
        config_name: Configuration environment name
        
    Returns:
        Flask application instance
    """
    # Setup directories first
    ensure_directories()
    
    # Get configuration
    config = get_config()
    
    # Create Flask app
    app = Flask(
        __name__,
        template_folder=config.TEMPLATES_FOLDER,
        static_folder=config.STATIC_FOLDER
    )
    
    # Load configuration
    app.config.from_object(config)
    
    # Setup logging
    setup_logging(app)
    
    # Initialize database
    init_db(config.DATABASE_PATH)
    app.logger.info(f"Database initialized: {config.DATABASE_PATH}")
    
    # Register blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(operations_bp)
    app.register_blueprint(admin_bp)
    
    # Register before/after request handlers
    @app.route('/favicon.ico')
    def favicon():
        """Serve favicon when available; otherwise avoid noisy 404 in browser console."""
        favicon_path = Path(app.static_folder) / 'favicon.ico'
        if favicon_path.exists():
            return send_from_directory(app.static_folder, 'favicon.ico')
        return Response(status=204)

    @app.before_request
    def before_request():
        """Execute before each request."""
        # Check for valid session
        token = session.get('token')
        if token:
            # Validate session
            session_data = validate_session(token)
            if not session_data:
                session.clear()
            else:
                # Update last activity
                update_session_activity(token)
                
                # Update session user info
                user_data = get_user_from_token(token)
                if user_data:
                    session['user_id'] = user_data['user_id']
                    session['company_id'] = user_data['company_id']
                    session['role'] = user_data['role']
        
        # Log request (excluding static files)
        if not request.path.startswith('/static'):
            app.logger.debug(f"{request.method} {request.path}")
    
    @app.after_request
    def after_request(response):
        """Execute after each request."""
        # Add security headers
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'SAMEORIGIN'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
        
        return response
    
    # Register error handlers
    @app.errorhandler(400)
    def bad_request(error):
        """Handle 400 Bad Request."""
        return render_template('errors/400.html'), 400
    
    @app.errorhandler(401)
    def unauthorized(error):
        """Handle 401 Unauthorized."""
        return render_template('errors/401.html'), 401
    
    @app.errorhandler(403)
    def forbidden(error):
        """Handle 403 Forbidden."""
        return render_template('errors/403.html'), 403
    
    @app.errorhandler(404)
    def not_found(error):
        """Handle 404 Not Found."""
        return render_template('errors/404.html'), 404
    
    @app.errorhandler(500)
    def server_error(error):
        """Handle 500 Server Error."""
        app.logger.error(f"Server error: {error}")
        return render_template('errors/500.html'), 500
    
    # Register CLI commands
    @app.cli.command()
    def init_db_cmd():
        """Initialize the database."""
        init_db(config.DATABASE_PATH)
        print(f"Database initialized: {config.DATABASE_PATH}")
    
    @app.cli.command()
    def cleanup_sessions():
        """Clean up expired sessions."""
        count = cleanup_expired_sessions()
        print(f"Cleaned up {count} expired sessions")
    
    # Health check endpoint
    @app.route('/health', methods=['GET'])
    def health():
        """Health check endpoint for monitoring."""
        try:
            db = get_db()
            db.execute("SELECT 1", fetch=True)
            return {'status': 'healthy'}, 200
        except Exception as e:
            app.logger.error(f"Health check failed: {e}")
            return {'status': 'unhealthy', 'error': str(e)}, 500
    
    # Root route
    @app.route('/')
    def index():
        """Main dashboard/index page."""
        user_id = session.get('user_id')
        if not user_id:
            from flask import redirect, url_for
            return redirect(url_for('auth.login'))
        
        return render_template('index.html')
    
    app.logger.info("Flask app created successfully")
    
    return app


if __name__ == '__main__':
    app = create_app()
    
    # Run development server
    app.run(
        host='0.0.0.0',
        port=5000,
        debug=app.config['DEBUG'],
        use_reloader=True
    )
