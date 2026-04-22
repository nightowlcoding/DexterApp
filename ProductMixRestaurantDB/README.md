# ProductMixRestaurantDB

A comprehensive, scalable system for managing product mix databases across multiple restaurant locations. Create, track, and analyze product data at scale with centralized management.

## ✨ Features

### 🏢 Multi-Restaurant Support
- **Restaurant Factory**: Dynamically create new restaurant databases
- **Master Database**: Central registry of all restaurant instances
- **Unique Naming**: Automatic database generation from restaurant names
- **Easy Transfer**: Entire system portable - copy folder and run

### 📊 Product Mix Tracking
- Daily product movement tracking
- Revenue and cost analysis
- 30/60/90-day trending
- Bulk import (30+ files at once)

### 🗄️ Database Architecture
- **PostgreSQL** for production (multi-user, robust)
- **SQLite** option for lightweight deployment
- Automatic schema initialization
- Pre-configured with 12 product categories

### 🌐 Web Dashboard
- Clean, responsive Bootstrap UI
- Real-time analytics
- Interactive charts (Chart.js)
- Bulk upload interface

### 🔧 Utilities
- Database backup and restore
- Easy folder migration
- Logging and audit trails
- Configuration management

## 📁 Folder Structure

```
ProductMixRestaurantDB/
├── master_db/                    # Master database management
│   ├── __init__.py
│   ├── models.py                # Database models for master DB
│   └── factory.py               # Restaurant factory function (CREATE)
│
├── restaurant_templates/        # SQL schema templates
│   └── default.sql             # Default schema with 12 categories
│
├── product_mix_db/             # Original product mix database module
│   ├── database.py
│   ├── import_handler.py
│   ├── models.py
│   └── ...
│
├── product_mix_web/            # Flask web application
│   ├── app.py
│   ├── templates/
│   └── static/
│
├── config/
│   ├── settings.py            # Configuration management
│   └── __init__.py
│
├── utils/
│   ├── helpers.py             # Utility functions
│   └── __init__.py
│
├── migrations/                # Database migrations (future)
├── docker/                    # Docker configuration (future)
├── docs/                      # Documentation
├── data/                      # Data storage (databases, exports)
├── logs/                      # Application logs
├── backups/                   # Backup storage
│
├── setup.py                   # Setup script
├── .env.example              # Configuration template
└── README.md                 # This file
```

## 🚀 Quick Start

### 1. Install Dependencies

```bash
pip install sqlalchemy sqlalchemy-utils psycopg2-binary python-dotenv
```

### 2. Configure Environment

```bash
cp ProductMixRestaurantDB/.env.example ProductMixRestaurantDB/.env
# Edit .env with your database credentials
```

### 3. Run Setup

```bash
cd ProductMixRestaurantDB
python setup.py
```

### 4. Initialize Master Database

```bash
python master_db/factory.py
```

### 5. Create Your First Restaurant Database

```python
from master_db import create_new_restaurant_db

result = create_new_restaurant_db(
    restaurant_name="The Grill House",
    location="Downtown",
    region="CA"
)

print(result)
# Output:
# {
#     'success': True,
#     'restaurant_id': 'the_grill_house_abc123',
#     'database_name': 'the_grill_house',
#     'connection_string': 'postgresql://...',
#     'message': 'Successfully created database for The Grill House'
# }
```

## 📊 Create Restaurant Database Function

### Main Function: `create_new_restaurant_db()`

```python
from master_db import create_new_restaurant_db

result = create_new_restaurant_db(
    restaurant_name="My Restaurant",
    db_type='postgresql',              # or 'sqlite'
    host='localhost',
    port=5432,
    username='postgres',
    password='your_password',
    schema_template='default',
    location='Downtown',
    region='CA',
    extra_config={'timezone': 'UTC'}
)

# Returns:
{
    'success': True,
    'restaurant_id': str,
    'restaurant_name': str,
    'database_name': str,
    'connection_string': str,
    'db_record_id': str,
    'message': str
}
```

### What It Does:

1. **Generates Database Name**
   - Takes restaurant name: "The Grill House"
   - Generates DB name: "the_grill_house"
   - Ensures uniqueness and PostgreSQL compliance

2. **Creates Database**
   - Connects to PostgreSQL server
   - Creates new database
   - Validates creation

3. **Initializes Schema**
   - Runs SQL template (default.sql)
   - Creates 12 product categories
   - Sets up all tables:
     - product_categories
     - products
     - daily_product_mix
     - import_runs
     - product_trends
     - inventory_snapshots
     - users
     - audit_log
     - locations
     - settings

4. **Registers in Master Database**
   - Stores connection info
   - Records creation timestamp
   - Sets is_initialized = True
   - Returns database record ID

5. **Returns Success/Error**
   - Success: All connection details
   - Error: Detailed error message

### Factory Class: `RestaurantDatabaseFactory`

```python
from master_db import RestaurantDatabaseFactory

# Initialize factory
factory = RestaurantDatabaseFactory(
    master_db_url='postgresql://postgres:pass@localhost/restaurant_master'
)

# Connect to master database
factory.connect_master_db()

# Create restaurant database
result = factory.create_new_restaurant_db("My Restaurant")

# List all restaurants
restaurants = factory.list_all_restaurants()

# Get specific restaurant info
info = factory.get_restaurant_db_info('restaurant_id')

# Delete restaurant database
factory.delete_restaurant_db('restaurant_id', drop_data=True)

# Close connections
factory.close_master_db()
```

## 🗄️ Database Schema

### Master Database Tables

**restaurant_databases**
```
id                  VARCHAR(36)      - Unique ID
restaurant_id       VARCHAR(100)     - Restaurant identifier
restaurant_name     VARCHAR(255)     - Display name
database_name       VARCHAR(100)     - Database name (unique)
db_host             VARCHAR(255)     - Database host
db_port             INTEGER          - Database port
db_type             VARCHAR(20)      - 'postgresql' or 'sqlite'
created_at          TIMESTAMP        - Creation timestamp
is_active           BOOLEAN          - Active status
is_initialized      BOOLEAN          - Schema initialized?
location            VARCHAR(255)     - Restaurant location
region              VARCHAR(100)     - Region code
configuration       JSON             - Extra config
```

**database_backups**
```
id                  VARCHAR(36)      - Unique ID
restaurant_db_id    VARCHAR(36)      - Reference to restaurant
backup_timestamp    TIMESTAMP        - When backup occurred
backup_location     VARCHAR(255)     - Backup file path
backup_size_mb      INTEGER          - Size in MB
status              VARCHAR(50)      - 'in_progress', 'completed', 'failed'
```

### Restaurant Database Tables (Auto-created)

Each new restaurant database includes:
- product_categories
- products
- daily_product_mix (main tracking)
- import_runs (audit)
- product_trends (analytics)
- inventory_snapshots
- users
- audit_log
- locations
- settings

## 🔌 Configuration

### Environment Variables (.env)

```bash
# Master Database
MASTER_DB_TYPE=postgresql
MASTER_DB_HOST=localhost
MASTER_DB_PORT=5432
MASTER_DB_NAME=restaurant_master
MASTER_DB_USERNAME=postgres
MASTER_DB_PASSWORD=your_password

# Restaurant Defaults
RESTAURANT_DB_TYPE=postgresql
RESTAURANT_DB_HOST=localhost
RESTAURANT_DB_PORT=5432

# Web App
FLASK_ENV=development
FLASK_PORT=5000

# Storage
DATA_DIR=./data
BACKUP_DIR=./data/backups
```

## 📚 Usage Examples

### Example 1: Create Multiple Restaurants

```python
from master_db import RestaurantDatabaseFactory

factory = RestaurantDatabaseFactory()
factory.connect_master_db()

restaurants = [
    "The Grill House",
    "Joe's Pizza & Pasta",
    "Burger Kingdom",
    "Sushi Paradise"
]

for name in restaurants:
    result = factory.create_new_restaurant_db(
        restaurant_name=name,
        location="Downtown",
        region="CA"
    )

    if result['success']:
        print(f"✓ Created: {name}")
    else:
        print(f"✗ Failed: {result['error']}")

factory.close_master_db()
```

### Example 2: List All Restaurants

```python
from master_db import RestaurantDatabaseFactory

factory = RestaurantDatabaseFactory()
factory.connect_master_db()

restaurants = factory.list_all_restaurants()

print("All Restaurants:")
for r in restaurants:
    print(f"  - {r['restaurant_name']} ({r['database_name']})")
    print(f"    Created: {r['created_at']}")
    print(f"    Active: {r['is_active']}")

factory.close_master_db()
```

### Example 3: Backup and Move

```python
from utils.helpers import backup_directory, move_restaurant_db_folder
from pathlib import Path

# Backup current location
source = Path('/current/path/ProductMixRestaurantDB')
backup_path = backup_directory(source)
print(f"Backup created: {backup_path}")

# Move to new location
destination = Path('D:/Restaurants/ProductMixRestaurantDB')
success = move_restaurant_db_folder(source, destination, create_backup=True)

if success:
    print(f"Moved to: {destination}")
```

## 🛠️ Utilities

### Helper Functions

**backup_database()**
```python
from utils.helpers import backup_database

backup_path = backup_database('/path/to/database.db')
```

**backup_directory()**
```python
from utils.helpers import backup_directory
from pathlib import Path

backup_path = backup_directory(Path('ProductMixRestaurantDB'))
```

**move_restaurant_db_folder()**
```python
from utils.helpers import move_restaurant_db_folder
from pathlib import Path

move_restaurant_db_folder(
    Path('/current'),
    Path('/new/location'),
    create_backup=True
)
```

**print_directory_tree()**
```python
from utils.helpers import print_directory_tree

print_directory_tree(Path('/path/to/folder'))
```

## 🌐 Web Dashboard

Start the web application:

```bash
cd ProductMixRestaurantDB/product_mix_web
python app.py
```

Visit: `http://localhost:5000`

Features:
- Select restaurant from dropdown
- Upload daily product mix files
- View analytics and trends
- Export reports

## 📦 Database Transfer

### Moving to Different Location

1. **Create backup:**
   ```bash
   python -c "from utils.helpers import backup_directory; backup_directory('ProductMixRestaurantDB')"
   ```

2. **Move folder:**
   ```bash
   # Copy to new location
   xcopy ProductMixRestaurantDB D:\NewLocation\ /E
   ```

3. **Update configuration:**
   ```bash
   # Edit .env with new paths if needed
   ```

4. **Verify:**
   ```bash
   cd D:\NewLocation\ProductMixRestaurantDB
   python setup.py
   ```

## 🔒 Security

- Master database password stored in .env (keep secret!)
- Audit logging of all changes
- Role-based access control (users table)
- Backup before dangerous operations

## 📈 Scalability

- **Single Server**: Up to 100+ restaurants on one PostgreSQL instance
- **Distributed**: Each restaurant can use separate PostgreSQL server
- **Load Balanced**: Web app is stateless, can run multiple instances
- **Backup**: Automated backup scheduling (configurable)

## 🐳 Docker Support (Future)

Docker configuration files included for easy deployment:
- PostgreSQL container
- Python app container
- docker-compose.yml for orchestration

## 📖 Documentation

Full documentation in `/docs` folder:
- API Reference
- Database Schema Details
- Deployment Guide
- Troubleshooting

## ⚙️ Configuration

See `config/settings.py` for all available configuration options.

Key settings:
- **LOG_LEVEL**: INFO, DEBUG, WARNING, ERROR
- **BACKUP_ENABLED**: Enable/disable automatic backups
- **API_TIMEOUT**: Request timeout in seconds
- **MAX_UPLOAD_SIZE**: Maximum file upload size

## 🔄 Workflow

```
1. Company wants to track product mix
        ↓
2. Admin creates new restaurant database
   create_new_restaurant_db("Restaurant Name")
        ↓
3. System automatically:
   - Generates database name
   - Creates PostgreSQL database
   - Initializes schema (12 categories)
   - Registers in master database
        ↓
4. Restaurant staff uploads daily Excel files
        ↓
5. Data tracked in database
        ↓
6. Analytics/reports generated
        ↓
7. Can easily transfer system to new server
```

## 🆘 Troubleshooting

### PostgreSQL Connection Failed
```bash
# Check PostgreSQL is running
psql -U postgres -h localhost -c "SELECT 1"

# Check .env credentials
cat .env | grep MASTER_DB
```

### Database Already Exists
```python
# Delete existing database first
from master_db import RestaurantDatabaseFactory

factory = RestaurantDatabaseFactory()
factory.connect_master_db()
factory.delete_restaurant_db('restaurant_id', drop_data=True)
```

### Schema Initialization Failed
- Check .env database credentials
- Verify restaurant_templates/default.sql exists
- Check PostgreSQL has proper permissions

## 📞 Support

For issues or questions:
1. Check docs/ folder
2. Review error logs in logs/ folder
3. Check .env configuration
4. Verify PostgreSQL is running and accessible

## 📄 License

Part of AIO-Python project

---

**Ready to scale your restaurant operations!** 🚀
