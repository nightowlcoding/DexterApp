# Category and Inventory Requirements System

Complete system for creating product categories, managing inventory, and calculating ordering requirements based on consumption patterns.

## 🎯 Overview

This system helps restaurants by automating inventory management:

1. **Create Categories**: Define product categories with custom settings
2. **Track Consumption**: Record daily consumption patterns
3. **Calculate Requirements**: Automatically calculate how much to order
4. **Generate Recommendations**: Get ordering suggestions based on data

## 📋 Key Components

### 1. Category Builder (`category_builder.py`)

Interactive system for creating product categories by answering guided questions.

**Questions Asked:**
- Category name and description
- How items are measured (pieces, pounds, oz, gallons)
- Case quantity (units per case)
- Supplier information
- Lead time from supplier
- Storage location and requirements
- Average and peak daily consumption
- Reorder points and safety stock

**Usage:**

```python
from utils.category_builder import CategoryBuilder

builder = CategoryBuilder()

# Interactive mode (asks all questions)
config = builder.build_category_cli()

# Display results
builder.display_summary()

# Calculate requirements
requirements = builder.calculate_inventory_requirements()
```

### 2. Inventory Models (`inventory_models.py`)

SQLAlchemy database models for storing:

- **ProductCategory**: Category with consumption and storage settings
- **Product**: Individual products in a category
- **InventoryRequirement**: Calculated inventory needs
- **InventoryAdjustment**: Track inventory changes
- **ConsumptionHistory**: Historical consumption data

**Database Schema:**

```python
ProductCategory:
  ├─ category_name
  ├─ description
  ├─ unit_type (pieces, lbs, oz, gallons)
  ├─ case_quantity
  ├─ supplier
  ├─ lead_time_days
  ├─ average_daily_consumption
  ├─ peak_daily_consumption
  ├─ reorder_point
  ├─ safety_stock
  └─ storage_location

InventoryRequirement:
  ├─ average_daily_consumption
  ├─ peak_daily_consumption
  ├─ recommended_order_qty_cases
  ├─ min_inventory_required
  └─ calculated_at
```

### 3. Inventory Calculator (`inventory_calculator.py`)

Mathematical calculations for inventory optimization.

**Calculations Performed:**

- **Reorder Point (ROP)**
  ```
  ROP = (Avg Daily Consumption × Lead Time) + Safety Stock
  ```

- **Lead Time Demand**
  ```
  LTD = Avg Daily Consumption × Lead Time Days
  ```

- **Safety Stock**
  ```
  Safety Stock = (Peak Consumption - Avg Consumption) × Lead Time
  ```

- **Economic Order Quantity (EOQ)**
  ```
  EOQ = √(2 × Annual Demand × Order Cost / Holding Cost)
  ```

**Usage:**

```python
from utils.inventory_calculator import InventoryCalculator

calc = InventoryCalculator()

# Calculate comprehensive requirements
requirements = calc.calculate_inventory_requirements_comprehensive(
    category_name="Chicken Wings",
    average_daily_consumption=100,
    peak_daily_consumption=150,
    case_quantity=250,
    lead_time_days=2,
    safety_stock=50,
    reorder_point=300
)

# Results include:
# - Recommended order quantities
# - Reorder points
# - Annual consumption estimates
# - Order frequency
```

### 4. CLI Tool (`inventory_cli.py`)

Complete interactive command-line interface for managing inventory.

## 🚀 Quick Start

### Run Interactive CLI

```bash
cd ProductMixRestaurantDB
python -m utils.inventory_cli
```

### Menu Options

```
1. Create New Category
   └─ Answer guided questions about product category
   
2. View Categories
   └─ See all created categories and their settings
   
3. Add Product to Category
   └─ Add individual products to categories
   
4. Manage Inventory Requirements
   └─ Calculate requirements for a category
   
5. View Inventory Recommendations
   └─ See ordering suggestions
   
6. Generate Reports
   └─ Export category and inventory data
   
7. Exit
```

## 📊 Example Workflow

### Step 1: Create Category

```
Category Name: Chicken Wings
Description: Wings and wing-based dishes
Unit Type: pieces
Case Quantity: 250 per case
Supplier: US Foods
Lead Time: 2 days
Storage Location: Freezer
Average Daily Consumption: 100 orders
Peak Daily Consumption: 150 orders (Saturdays)
Reorder Point: 300 orders
Safety Stock: 50 orders
```

### Step 2: Calculate Requirements

```
Category: Chicken Wings
Lead Time Demand (avg): 200 orders
Safety Stock: 50 orders

Total Inventory Needed: 250 orders
Cases to Order (avg): 1 case (250/250)

Peak Scenario:
Lead Time Demand (peak): 300 orders
Total Inventory Needed: 350 orders
Cases to Order (peak): 2 cases (350/250 = 1.4 → 2)

Annual Metrics:
- Annual consumption: 36,500 orders
- Orders per year: ~36 orders
- Reorder every ~10 days
```

### Step 3: View Recommendations

```
Chicken Wings:
  → Order 1 case (average scenario)
  → Order 2 cases (peak scenario)
  → Every ~10 days
```

## 🔢 Inventory Formulas

### Reorder Point Calculation

```
ROP = (D × L) + SS

Where:
  D  = Average daily demand (units)
  L  = Lead time (days)
  SS = Safety stock (units)
```

**Example:**
```
Average daily consumption: 100 orders
Lead time: 2 days
Safety stock: 50 orders

ROP = (100 × 2) + 50 = 250 orders

When inventory reaches 250 orders, place a new order
```

### Safety Stock Calculation

```
SS = (Peak Demand - Average Demand) × Lead Time

Where:
  Peak Demand    = Maximum daily consumption
  Average Demand = Average daily consumption
  Lead Time      = Days to receive order
```

**Example:**
```
Average daily: 100 orders
Peak daily: 150 orders
Lead time: 2 days

SS = (150 - 100) × 2 = 100 orders

Keep 100 extra orders in stock for peak days
```

### Order Quantity Calculation

```
Average Scenario:
  Order Qty = ((Avg Daily × Lead Time) + Safety Stock) / Case Size
  Order Qty = ((100 × 2) + 50) / 250 = 1 case

Peak Scenario:
  Order Qty = ((Peak Daily × Lead Time) + Safety Stock) / Case Size
  Order Qty = ((150 × 2) + 50) / 250 = 1.4 → 2 cases (rounded up)
```

## 📈 Usage by Consumption Level

### Low Consumption Category

```
Ingredient: Caviar
Average daily: 2 oz
Lead time: 3 days
Safety stock: 2 oz

ROP = (2 × 3) + 2 = 8 oz
Order 1 case when inventory ≤ 8 oz
```

### Medium Consumption Category

```
Ingredient: Chicken Breast
Average daily: 50 lbs
Lead time: 2 days
Safety stock: 20 lbs

ROP = (50 × 2) + 20 = 120 lbs
Order when inventory ≤ 120 lbs
```

### High Consumption Category

```
Ingredient: French Fries
Average daily: 200 lbs
Lead time: 1 day
Safety stock: 50 lbs

ROP = (200 × 1) + 50 = 250 lbs
Order when inventory ≤ 250 lbs
```

## 💾 Saving Categories to Database

### Programmatic Use

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from utils.inventory_models import Base, ProductCategory, Product

# Create database connection
engine = create_engine('postgresql://user:pass@localhost/restaurant_db')
Base.metadata.create_all(engine)

Session = sessionmaker(bind=engine)
session = Session()

# Create category from builder
from utils.category_builder import CategoryBuilder
builder = CategoryBuilder()
config = builder.build_category_cli()

# Save to database
category = ProductCategory(
    restaurant_db_id='restaurant_123',
    category_name=config.category_name,
    description=config.description,
    unit_type=config.unit_type,
    case_quantity=config.case_quantity,
    supplier=config.supplier,
    lead_time_days=config.lead_time_days,
    average_daily_consumption=config.average_daily_consumption,
    peak_daily_consumption=config.peak_daily_consumption,
    reorder_point=config.reorder_point,
    safety_stock=config.safety_stock,
)

session.add(category)
session.commit()

print(f"Saved: {category.category_name}")
```

### Add Products to Category

```python
# Add products to category
products = [
    "6pc Wings w Fries",
    "10pc Wings w Fries",
    "20pc Wings",
    "Wings & Tenders",
]

for product_name in products:
    product = Product(
        restaurant_db_id='restaurant_123',
        product_name=product_name,
        category_id=category.id,
        multiplier=1.0
    )
    session.add(product)

session.commit()
```

## 📊 Reports & Analysis

### Generate Inventory Summary

```python
from utils.inventory_calculator import InventoryCalculator

calc = InventoryCalculator()

# Get all requirements
for category in all_categories:
    reqs = calc.calculate_inventory_requirements_comprehensive(
        category_name=category.category_name,
        average_daily_consumption=category.average_daily_consumption,
        peak_daily_consumption=category.peak_daily_consumption,
        case_quantity=category.case_quantity,
        lead_time_days=category.lead_time_days,
    )
    
    print(f"{category.category_name}:")
    print(f"  Order: {reqs['recommended_order_qty_avg_scenario']} cases")
    print(f"  Frequency: ~every {reqs['reorder_frequency_days_avg']:.0f} days")
    print(f"  Annual: {reqs['annual_orders_avg_scenario']:.0f} orders/year")
```

### Forecast Consumption

```python
# Forecast based on historical data
historical = [
    ('2026-01-15', 100),
    ('2026-01-16', 105),
    ('2026-01-17', 110),
    ('2026-01-18', 150),  # Saturday - peak
]

forecast = calc.calculate_consumption_forecast(
    historical_data=historical,
    forecast_days=30
)

print(f"Average: {forecast['historical_average']:.0f} orders/day")
print(f"Peak: {forecast['historical_max']:.0f} orders")
print(f"Trend: {forecast['trend']:.2f} orders/day increase")
```

### Ordering Recommendations

```python
recommendation = calc.generate_ordering_recommendation(
    category_name="Chicken Wings",
    current_inventory=150,
    reorder_point=300,
    recommended_order_qty_cases=2,
    case_quantity=250
)

print(f"Current Inventory: {recommendation['current_inventory']} orders")
print(f"Reorder Point: {recommendation['reorder_point']} orders")
print(f"Should Order Now: {recommendation['should_order_now']}")

if recommendation['should_order_now']:
    print(f"Order: {recommendation['recommended_order_quantity_cases']} cases")
```

## 🔧 Advanced Features

### Import Historical Data

```python
from datetime import datetime, timedelta
from utils.inventory_models import ConsumptionHistory

# Import data from spreadsheet
for row in historical_data:
    history = ConsumptionHistory(
        restaurant_db_id='restaurant_123',
        category_id=category.id,
        date=row['date'],
        quantity_consumed=row['qty'],
        unit_type='pieces',
        day_of_week=row['day'],
        source='manual_entry'
    )
    session.add(history)

session.commit()
```

### Track Inventory Adjustments

```python
from utils.inventory_models import InventoryAdjustment

# Log delivery
delivery = InventoryAdjustment(
    restaurant_db_id='restaurant_123',
    category_id=category.id,
    adjustment_type='received',
    quantity=500,
    unit_type='pieces',
    reason='Delivery from US Foods',
    adjusted_by='Manager John'
)
session.add(delivery)

# Log damage/waste
waste = InventoryAdjustment(
    restaurant_db_id='restaurant_123',
    category_id=category.id,
    adjustment_type='damaged',
    quantity=-25,
    unit_type='pieces',
    reason='Freezer malfunction - thawed products',
    adjusted_by='Chef Maria'
)
session.add(waste)

session.commit()
```

## 📈 Benefits

✓ **Reduce Stockouts**: Know exactly how much to keep in stock
✓ **Lower Waste**: Order only what you need
✓ **Better Forecasting**: Plan for peak days and seasons
✓ **Save Money**: Optimize ordering to reduce costs
✓ **Less Manual Work**: Automated calculations and recommendations
✓ **Data-Driven**: Make decisions based on actual consumption

## 🆘 Troubleshooting

### Issue: Categories saved but not retrieving

```python
# Make sure database connection is correct
engine = create_engine('postgresql://user:pass@localhost/restaurant_db')
Base.metadata.create_all(engine)

Session = sessionmaker(bind=engine)
session = Session()

# Check if data exists
categories = session.query(ProductCategory).filter_by(
    restaurant_db_id='restaurant_123'
).all()

print(f"Found {len(categories)} categories")
```

### Issue: Calculations seem wrong

- Verify consumption data is in correct units (pieces vs lbs)
- Check lead time is realistic
- Confirm case quantities match your supplier

## 📞 Support

For questions or issues:
1. Check the calculation formulas above
2. Verify input data
3. Review the CLI tool output for detailed numbers

---

**Ready to optimize your inventory!** 🏪
