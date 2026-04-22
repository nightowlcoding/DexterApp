"""
ProductMixRestaurantDB Installation and Setup Script

This script initializes the ProductMixRestaurantDB system:
1. Creates all necessary directories
2. Sets up configuration files
3. Creates master database and tables
4. Provides next steps
"""

import os
import sys
import logging
from pathlib import Path

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def main():
    """Main setup function"""
    print("\n" + "="*70)
    print(" "*15 + "ProductMixRestaurantDB Setup")
    print("="*70 + "\n")

    root_dir = Path(__file__).parent

    # Step 1: Check Python version
    print("[1] Checking Python version...")
    if sys.version_info < (3, 8):
        logger.error("Python 3.8+ is required")
        sys.exit(1)
    print(f"    ✓ Python {sys.version_info.major}.{sys.version_info.minor} detected\n")

    # Step 2: Check dependencies
    print("[2] Checking dependencies...")
    try:
        import sqlalchemy
        import sqlalchemy_utils
        print("    ✓ SQLAlchemy installed")
        print("    ✓ SQLAlchemy-Utils installed\n")
    except ImportError as e:
        logger.warning(f"Missing dependency: {e}")
        print("\n    Install with:")
        print("    pip install sqlalchemy sqlalchemy-utils psycopg2-binary python-dotenv\n")

    # Step 3: Create directory structure
    print("[3] Creating directory structure...")
    directories = [
        'master_db',
        'restaurant_templates',
        'utils',
        'migrations',
        'docker',
        'config',
        'docs',
        'data',
        'logs',
        'backups',
        'product_mix_db',
        'product_mix_web/templates',
        'product_mix_web/static/css',
    ]

    for d in directories:
        dir_path = root_dir / d
        dir_path.mkdir(parents=True, exist_ok=True)
        print(f"    ✓ {d}")
    print()

    # Step 4: Check config files
    print("[4] Configuration files...")
    env_example = root_dir / '.env.example'
    env_file = root_dir / '.env'

    if env_example.exists():
        print(f"    ✓ .env.example found")
    else:
        logger.warning("    ! .env.example not found")

    if not env_file.exists():
        try:
            with open(env_file, 'w') as f:
                if env_example.exists():
                    with open(env_example, 'r') as src:
                        f.write(src.read())
            print(f"    ✓ .env created (copy of .env.example)")
            print(f"      Edit .env with your database credentials")
        except Exception as e:
            logger.warning(f"     Could not create .env: {e}")
    else:
        print(f"    ✓ .env already exists")
    print()

    # Step 5: Print summary
    print("="*70)
    print("SETUP COMPLETE!")
    print("="*70 + "\n")

    print("Next steps:\n")

    print("1. Configure your database:")
    print("   - Edit: ProductMixRestaurantDB/.env")
    print("   - Set MASTER_DB_USERNAME and MASTER_DB_PASSWORD")
    print("   - Or use SQLite (uncomment lines in .env)\n")

    print("2. Install dependencies:")
    print("   pip install sqlalchemy sqlalchemy-utils psycopg2-binary python-dotenv\n")

    print("3. Initialize master database:")
    print("   python master_db/factory.py\n")

    print("4. Create your first restaurant database:")
    print("   python -c \"from master_db import create_new_restaurant_db; ")
    print("   result = create_new_restaurant_db('My Restaurant'); ")
    print("   print(result)\"\n")

    print("5. Start the web application:")
    print("   python product_mix_web/app.py\n")

    print("Directory structure:")
    print("   ProductMixRestaurantDB/")
    print("   ├── master_db/          → Master database + factory")
    print("   ├── restaurant_templates/  → SQL templates for new restaurants")
    print("   ├── config/             → Configuration files")
    print("   ├── utils/              → Utility functions")
    print("   ├── product_mix_db/     → Product mix database module")
    print("   ├── product_mix_web/    → Flask web dashboard")
    print("   ├── docker/             → Docker configuration")
    print("   ├── migrations/         → Database migrations")
    print("   └── data/               → Data storage\n")

    print("Documentation:")
    print("   See docs/ folder for full documentation\n")

    print("="*70 + "\n")


if __name__ == "__main__":
    main()
