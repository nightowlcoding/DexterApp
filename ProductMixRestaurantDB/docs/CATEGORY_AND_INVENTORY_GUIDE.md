# Complete Guide: Category Creation & Inventory Management

## What's New

You now have a complete system for:

1. ✅ **Creating Custom Product Categories** - Interactive Q&A builder
2. ✅ **Managing Products** - Associate products with categories
3. ✅ **Calculating Inventory Requirements** - Based on consumption patterns
4. ✅ **Smart Ordering** - Recommendations for quantities and timing

## System Components

```
ProductMixRestaurantDB/
└── utils/
    ├── category_builder.py          ← Create categories interactively
    ├── inventory_calculator.py      ← Calculate requirements
    ├── inventory_models.py          ← Database models
    ├── inventory_cli.py             ← Complete CLI tool
    └── __init__.py
```

## 📖 Quick Start Guide

### Step 1: Run the Interactive CLI

```bash
cd ProductMixRestaurantDB
python -m utils.inventory_cli
```

You'll see:
```
═══════════════════════════════════════════════════════════════════════
                    PRODUCT & INVENTORY MANAGEMENT
═══════════════════════════════════════════════════════════════════════

Main Menu:
  1. Create New Category
  2. View Categories
  3. Add Product to Category
  4. Manage Inventory Requirements
  5. View Inventory Recommendations
  6. Generate Reports
  7. Exit
```

### Step 2: Create Your First Category

Select **Option 1: Create New Category**

You'll answer questions about:
```
SECTION 1: Basic Information
  ✓ Category Name
  ✓ Description

SECTION 2: Unit Configuration
  ✓ How items are measured (pieces, pounds, oz, gallons)
  ✓ Weight per piece (if applicable)
  ✓ Quantity per case

SECTION 3: Supplier Information
  ✓ Supplier Name
  ✓ Lead Time (days)

SECTION 4: Storage & Handling
  ✓ Storage Location
  ✓ Temperature Control
  ✓ Shelf Life

SECTION 5: Consumption Requirements
  ✓ Average Daily Consumption
  ✓ Peak Daily Consumption

SECTION 6: Reorder Logic
  ✓ Reorder Point
  ✓ Safety Stock

SECTION 7: Additional Notes
  ✓ Special requirements
```

### Complete Example: Creating "Chicken Wings"

```
Category Name: Chicken Wings
Description: All chicken wing dishes and platters

Unit Type: pieces
Case Quantity: 250 per case

Supplier Name: US Foods
Lead Time: 2 days

Storage Location: Freezer
Temperature Control: Yes
Shelf Life: 180 days

Average Daily Consumption: 100 orders
Peak Daily Consumption: 150 orders (Saturdays)

Reorder Point: 300 orders
Safety Stock: 50 orders

Notes: Order more for holiday weekends
```

### Results After Answering Questions

The system automatically calculates:

```
╔════════════════════════════════════════════════════╗
║           INVENTORY REQUIREMENTS SUMMARY            ║
╠════════════════════════════════════════════════════╣
║                                                    ║
║  Category: Chicken Wings                           ║
║  Supplier: US Foods                                ║
║  Lead Time: 2 days                                 ║
║                                                    ║
║  Average Daily Consumption: 100 orders             ║
║  Peak Daily Consumption: 150 orders                ║
║                                                    ║
║  Recommended Order Quantity (average): 1 case      ║
║  Recommended Order Quantity (peak): 2 cases        ║
║                                                    ║
║  Annual Consumption: 36,500 orders                 ║
║  Orders Per Year: ~36                              ║
║  Order Frequency: ~every 10 days                   ║
║                                                    ║
╚════════════════════════════════════════════════════╝
```

### Step 3: Add Products to Category

Select **Option 3: Add Product to Category**

For Chicken Wings, you might add:
- 6pc Wings w Fries
- 10pc Wings w Fries
- 20pc Wings
- Wings & Tenders Combo
- Boneless Wings Platter

Each product goes in the database linked to the category.

### Step 4: View Recommendations

Select **Option 5: View Inventory Recommendations**

See ordering suggestions:
```
Chicken Wings:
  → Order 1 case (average scenario)
  → (~every 10 days)

Chicken Boneless:
  → Order 1 case (average scenario)
  → (~every 12 days)

... and so on for all categories ...
```

### Step 5: Generate Reports

Select **Option 6: Generate Reports**

Get a complete inventory report:
```
Total Categories: 12
Total Products: 95

Chicken Wings
  Supplier: US Foods
  Lead Time: 2 days
  Daily Consumption: 100 orders
  → Order: 1 cases

Beef Cutlets
  Supplier: Sysco
  Lead Time: 3 days
  Daily Consumption: 35 orders
  → Order: 1 cases

... and so on ...
```

## 🔬 The Math Behind It

### Reorder Point Formula

```
ROP = (Average Daily Consumption × Lead Time) + Safety Stock
```

**Example:**
```
Average daily consumption: 100 orders
Lead time from supplier: 2 days
Safety stock (buffer): 50 orders

ROP = (100 × 2) + 50 = 250 orders

Action: When inventory reaches 250 orders, place a new order
```

### Safety Stock Formula

```
Safety Stock = (Peak Consumption - Average Consumption) × Lead Time
```

**Example:**
```
Peak daily: 150 orders (Saturday)
Average daily: 100 orders
Lead time: 2 days

Safety Stock = (150 - 100) × 2 = 100 orders

Action: Keep extra 100 orders in stock for peak days
```

### Order Quantity Formula

```
Order Quantity = Total Units Needed ÷ Case Size
```

**Example:**
```
Average Scenario:
  Units needed = (100 × 2) + 50 = 250
  Order Quantity = 250 ÷ 250 = 1 case

Peak Scenario:
  Units needed = (150 × 2) + 50 = 350
  Order Quantity = 350 ÷ 250 = 1.4 → 2 cases (rounded up)
```

## 💾 Saving to Database

After creating categories in the CLI, save them to your database:

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from utils.inventory_models import Base, ProductCategory

# Connect to your restaurant database
engine = create_engine('postgresql://user:pass@localhost/restaurant_db')
Base.metadata.create_all(engine)

Session = sessionmaker(bind=engine)
session = Session()

# Save category
category = ProductCategory(
    restaurant_db_id='restaurant_001',
    category_name='Chicken Wings',
    description='Wing-based dishes',
    unit_type='pieces',
    case_quantity=250,
    supplier='US Foods',
    lead_time_days=2,
    storage_location='Freezer',
    average_daily_consumption=100,
    peak_daily_consumption=150,
    reorder_point=300,
    safety_stock=50,
)

session.add(category)
session.commit()

print(f"Saved: {category.category_name}")
```

## 🎯 Real-World Examples

### Example 1: High Turnover Item (Fries)

```
Category: French Fries
Unit: Pounds
Case Size: 50 lbs

Average Daily: 200 lbs
Peak Daily: 300 lbs
Lead Time: 1 day
Safety Stock: 50 lbs

ROP = (200 × 1) + 50 = 250 lbs
Order: 6 cases (300 lbs) in peak scenario
Frequency: Every 3-4 days
```

### Example 2: Specialized Item (Caviar)

```
Category: Caviar (expensive, low volume)
Unit: Ounces
Case Size: 16 oz

Average Daily: 2 oz
Peak Daily: 5 oz
Lead Time: 3 days
Safety Storage: 2 oz

ROP = (2 × 3) + 2 = 8 oz
Order: 1 case (16 oz)
Frequency: Every 8 days
```

### Example 3: Moderate Item (Chicken Breast)

```
Category: Chicken Breast 6oz
Unit: Pounds
Case Size: 60 lbs

Average Daily: 50 lbs
Peak Daily: 75 lbs
Lead Time: 2 days
Safety Stock: 20 lbs

ROP = (50 × 2) + 20 = 120 lbs
Order: 4 cases (240 lbs) in peak scenario
Frequency: Every 5 days
```

## 📊 Key Metrics You Get

For each category, the system calculates:

| Metric | Used For |
|--------|----------|
| **Reorder Point** | When to place order |
| **Order Quantity** | How much to order |
| **Lead Time Demand** | How much consumed while waiting |
| **Safety Stock** | Buffer for peak days |
| **Annual Consumption** | Yearly planning |
| **Order Frequency** | How often to order |
| **Days Between Orders** | Scheduling |

## 🔄 Workflow

1. **Create Category**
   - Answer guided questions
   - System calculates requirements automatically

2. **Add Products**
   - Associate menu items with category
   - Track which dishes use the product

3. **Monitor Inventory**
   - Check current stock levels
   - Compare to reorder point

4. **Place Orders**
   - Use recommended quantities
   - Follow timing suggestions

5. **Record Adjustments**
   - Log deliveries
   - Track waste/damage
   - Update consumption data

6. **Analyze & Optimize**
   - Review reports
   - Adjust forecasts
   - Fine-tune parameters

## 📈 Benefits

✅ **Never Stockout**: Always have enough inventory
✅ **Reduce Waste**: Order only what you need
✅ **Better Planning**: Know consumption patterns
✅ **Save Money**: Optimize order quantities
✅ **Time Saving**: Automated calculations
✅ **Data-Driven**: Base decisions on facts
✅ **Peak Ready**: Handle busy days confidently

## 🆘 Common Questions

### Q: What if my consumption changes?
**A:** Re-run the category setup to update the consumption data. The system recalculates everything automatically.

### Q: Should I order more than recommended?
**A:** Only for items prone to spoilage or for peak seasons. The system already includes safety stock for normal variations.

### Q: How often should I update consumption data?
**A:** Monthly review is recommended. Weekly updates during major changes.

### Q: Can I track multiple suppliers?
**A:** Yes! Each category can have a different supplier with different lead times.

### Q: What if lead time changes?
**A:** The reorder point and order quantities will change. Update in the system, recalculate, and adjust orders accordingly.

## 🔧 Advanced Features

### Track Historical Data

```python
from utils.inventory_models import ConsumptionHistory

# Log daily consumption
history = ConsumptionHistory(
    restaurant_db_id='restaurant_001',
    category_id=category.id,
    date='2026-01-20',
    quantity_consumed=105,
    unit_type='pieces',
    day_of_week='Tuesday',
    is_peak_day=False,
    source='manual_entry'
)
session.add(history)
session.commit()
```

### Record Inventory Adjustments

```python
from utils.inventory_models import InventoryAdjustment

# Log delivery
delivery = InventoryAdjustment(
    restaurant_db_id='restaurant_001',
    category_id=category.id,
    adjustment_type='received',
    quantity=500,
    unit_type='pieces',
    reason='Delivery from US Foods - Order #12345',
    adjusted_by='Receiving Manager'
)
session.add(delivery)
session.commit()
```

### Generate Forecasts

```python
from utils.inventory_calculator import InventoryCalculator

calc = InventoryCalculator()

forecast = calc.calculate_consumption_forecast(
    historical_data=historical_records,
    forecast_days=30
)

print(f"Average: {forecast['historical_average']}")
print(f"Peak: {forecast['historical_max']}")
print(f"Forecast: {forecast['forecast']}")
```

## 📞 Support

For issues:
1. Check the formulas section above
2. Verify your input data
3. Review example calculations
4. Check the inventory_models.py docstrings

---

**Start managing your inventory smarter today!** 🎯
