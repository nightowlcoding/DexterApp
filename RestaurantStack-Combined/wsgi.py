"""
WSGI entry point for production deployment.
Used by gunicorn to run the application.
"""

import os
import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent
sys.path.insert(0, str(project_root))

# Set Flask environment if not already set
if 'FLASK_ENV' not in os.environ:
    os.environ['FLASK_ENV'] = 'production'

from app import create_app

# Create Flask app
app = create_app()

if __name__ == "__main__":
    app.run()
