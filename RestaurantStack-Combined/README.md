# RestaurantStack-Combined

A comprehensive restaurant management system combining the Manager App (daily operations, employees, cash management) and Inventory Control 3 (inventory tracking, product management, orders, ML reports) into a single, unified Flask application.

## Features

### 🔐 Security & Authentication
- PBKDF2 password hashing (100K iterations)
- Account lockout after failed attempts
- Session management with 30-minute inactivity timeout and 8-hour max session
- Multi-tenant support with role-based access control
- Audit logging for all actions

### 📊 Operations Management
- Daily log entry & tracking
- Cash manager (drawer counts, deductions)
- Employee management (add/edit/delete staff)
- Performance reports & analytics

### 📦 Inventory Management
- Product management (add/edit, pricing, quantities)
- Inventory tracking by location
- Order processing and tracking
- Invoice generation and PDF export
- ML-based reporting and analysis
- CSV import/export

### 🏢 Multi-Tenant
- Unlimited companies and locations
- Company-isolated data
- Role-based permissions (business_admin, manager, staff)
- Team invitations

## Project Structure

```
RestaurantStack-Combined/
├── app.py                    # Main Flask entry point
├── config.py                 # Configuration management
├── wsgi.py                   # Gunicorn entry point
├── requirements.txt          # Python dependencies
├── railway.json              # Railway deployment config
│
├── core/                     # Core system modules
│   ├── database.py          # SQLite database layer
│   ├── models.py            # Database ORM models
│   ├── session.py           # Session management
│   ├── security.py          # Auth decorators & security
│   └── utils.py             # Shared utilities
│
├── auth/                     # Authentication module
│   ├── routes.py            # /login, /register, /select-company
│   ├── logic.py             # Auth business logic
│   └── decorators.py        # Auth decorators (if separate)
│
├── inventory/               # Inventory Control module
│   ├── routes.py            # Product, order, invoice routes
│   ├── logic.py             # Inventory business logic
│   ├── models.py            # Inventory models
│   └── csv_handlers.py      # CSV import/export
│
├── operations/              # Daily Operations module
│   ├── routes.py            # Daily log, cash, employee routes
│   ├── logic.py             # Operations logic
│   ├── models.py            # Operations models
│   └── reports.py           # Report generation
│
├── admin/                   # Admin & Multi-tenant
│   ├── routes.py            # Company, user, location management
│   └── logic.py             # Admin business logic
│
├── api/                     # API endpoints (optional, for future mobile)
│   ├── inventory.py         # Inventory API
│   ├── reports.py           # Reports API
│   └── operations.py        # Operations API
│
├── templates/               # Jinja2 HTML templates
│   ├── base.html            # Base layout with navbar
│   ├── index.html           # Dashboard
│   ├── auth/                # Authentication templates
│   └── inventory/           # Inventory templates
│
├── static/                  # Static assets
│   ├── css/                 # Stylesheets
│   ├── js/                  # JavaScript
│   └── img/                 # Images & icons
│
└── README.md                # This file
```

## Development Setup

### Prerequisites
- Python 3.8+
- pip

### Installation

1. **Clone/navigate to project:**
```bash
cd RestaurantStack-Combined
```

2. **Create virtual environment:**
```bash
python -m venv venv
source venv/Scripts/activate  # Windows
# or
source venv/bin/activate      # Linux/Mac
```

3. **Install dependencies:**
```bash
pip install -r requirements.txt
```

4. **Initialize database:**
```bash
python -m flask db init
# or
python app.py
```

5. **Run development server:**
```bash
python app.py
```

The app will be available at `http://localhost:5000`

## Production Deployment

### Railway Deployment

1. **Connect GitHub repository to Railway**
2. **Configure environment variables:**
   - `FLASK_ENV=production`
   - `SECRET_KEY=<generate-secure-random-string>`
   - `DATABASE_PATH` (optional, defaults to home/Documents)

3. **Deploy:**
   Railway will automatically detect `railway.json` and deploy with Gunicorn

### GoDaddy Domain Configuration

1. **Get Railway URL** from deployed app
2. **Add CNAME record in GoDaddy DNS:**
   ```
   Subdomain: app
   Type: CNAME
   Value: <railway-app-url>
   TTL: 600 (or default)
   ```

3. **SSL Certificate:**
   Railway provides automatic HTTPS via Let's Encrypt

## Database Schema

### Core Tables (Multi-tenant)
- `users` — User accounts with PBKDF2-hashed passwords
- `companies` — Restaurant/venue information
- `locations` — Physical locations per company
- `user_companies` — User-company relationships & roles
- `sessions` — Active user sessions with timeout tracking

### Inventory Tables
- `products` — Product catalog with pricing
- `inventory` — Stock levels by location
- `orders` — Vendor orders
- `order_invoices` — Generated invoices

### Operations Tables
- `employees` — Staff information
- `daily_logs` — Daily shift logs with sales tracking
- `cash_entries` — Cash drawer counts

### Audit
- `audit_log` — All user actions with timestamp & IP

## Security

- ✅ PBKDF2 password hashing (100K iterations)
- ✅ Account lockout (5 attempts → 15 min lock)
- ✅ Session timeout (30 min inactivity, 8 hr max)
- ✅ SQL injection protection (parameterized queries)
- ✅ CSRF protection via Flask sessions
- ✅ Company data isolation
- ✅ Role-based access control
- ✅ Audit logging
- ✅ Secure headers (X-Frame-Options, CSP, etc.)

## Configuration

Configuration is managed via `config.py` with environment variable overrides:

| Variable | Default | Description |
|----------|---------|-------------|
| `FLASK_ENV` | development | Environment (development/production/testing) |
| `SECRET_KEY` | auto-generated | Session encryption key |
| `DATABASE_PATH` | ~/Documents/RestaurantStack-Combined/app.db | SQLite database location |
| `COMPANY_DATA_DIR` | ~/Documents/RestaurantStack-Combined/company_data | Company data storage |
| `LOGS_DIR` | ~/Documents/RestaurantStack-Combined/logs | Application logs |
| `UPLOAD_FOLDER` | ~/Documents/RestaurantStack-Combined/uploads | File uploads |

## API Endpoints (Planned)

### Authentication
- `POST /auth/login` — User login
- `POST /auth/register` — User registration
- `POST /auth/select-company` — Select company for session
- `POST /auth/logout` — Logout

### Inventory (Planned)
- `GET /inventory/api/products` — List products
- `POST /inventory/api/products` — Create product
- `GET /inventory/api/orders` — List orders
- `POST /inventory/api/orders` — Create order

### Operations (Planned)
- `POST /operations/daily-log` — Record daily log entry
- `GET /operations/daily-log` — List daily logs
- `POST /operations/cash-manager` — Record cash entry

### Admin (Planned)
- `GET /admin/companies` — List companies
- `POST /admin/companies` — Create company
- `GET /admin/users` — List users

## Logging

Logs are written to `logs/app.log` with rotating file handler (10 files, 10MB each).

Log levels:
- `DEBUG` — Development server
- `INFO` — Production logging
- `WARNING` — Issues but app continues
- `ERROR` — Errors that may cause problems

## Testing (Planned)

```bash
# Run tests
pytest tests/

# With coverage
pytest --cov=. tests/
```

## Contributing

1. Create a feature branch
2. Make changes
3. Write/update tests
4. Submit pull request

## License

Proprietary - RestaurantStack

## Support

For issues or questions, contact: support@restaurantstack.local

---

**Status:** Phase 1 Complete (Core + Auth)  
**Next Phases:** Inventory extraction, Operations extraction, Templates, Deployment testing
