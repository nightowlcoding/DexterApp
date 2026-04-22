"""
Category and Inventory Requirement Models

Database models for storing custom categories and inventory calculations.
"""

from sqlalchemy import create_engine, Column, String, Float, Integer, Boolean, DateTime, JSON, ForeignKey, Text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
from datetime import datetime
import uuid

Base = declarative_base()


class ProductCategory(Base):
    """
    Custom product category configuration

    Extended version of basic category with detailed settings for
    consumption tracking and inventory management.
    """
    __tablename__ = 'product_categories'

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_db_id = Column(String(36), nullable=False, index=True)

    # Basic info
    category_name = Column(String(255), nullable=False)
    description = Column(Text)

    # Unit configuration
    unit_type = Column(String(50), default='pieces')  # pieces, lbs, oz, gallons
    case_quantity = Column(Integer, nullable=False)
    is_weight_based = Column(Boolean, default=False)
    oz_per_piece = Column(Float, nullable=True)

    # Supplier info
    supplier = Column(String(255))
    lead_time_days = Column(Integer, default=0)

    # Storage
    storage_location = Column(String(255))
    temperature_controlled = Column(Boolean, default=False)
    shelf_life_days = Column(Integer, nullable=True)

    # Consumption data
    average_daily_consumption = Column(Float, default=0.0)
    peak_daily_consumption = Column(Float, default=0.0)

    # Reorder settings
    reorder_point = Column(Integer, default=0)
    safety_stock = Column(Integer, default=0)

    # Metadata
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    notes = Column(Text)

    # Relationships
    products = relationship("Product", back_populates="category")
    inventory_requirements = relationship("InventoryRequirement", back_populates="category")

    def __repr__(self):
        return f"<ProductCategory(name={self.category_name}, supplier={self.supplier})>"

    def to_dict(self):
        """Convert to dictionary"""
        return {
            'id': self.id,
            'category_name': self.category_name,
            'description': self.description,
            'unit_type': self.unit_type,
            'case_quantity': self.case_quantity,
            'supplier': self.supplier,
            'lead_time_days': self.lead_time_days,
            'storage_location': self.storage_location,
            'temperature_controlled': self.temperature_controlled,
            'shelf_life_days': self.shelf_life_days,
            'average_daily_consumption': self.average_daily_consumption,
            'peak_daily_consumption': self.peak_daily_consumption,
            'reorder_point': self.reorder_point,
            'safety_stock': self.safety_stock,
            'created_at': self.created_at.isoformat() if self.created_at else None,
        }


class Product(Base):
    """
    Individual product associated with a category

    Each product in daily_product_mix maps to a category.
    This model tracks product-specific information.
    """
    __tablename__ = 'products'

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_db_id = Column(String(36), nullable=False, index=True)

    product_name = Column(String(255), nullable=False)
    category_id = Column(String(36), ForeignKey('product_categories.id'), nullable=False)
    multiplier = Column(Float, default=1.0)  # How many of this product per case

    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship
    category = relationship("ProductCategory", back_populates="products")

    def __repr__(self):
        return f"<Product(name={self.product_name}, category={self.category})>"


class InventoryRequirement(Base):
    """
    Calculated inventory requirements for a category

    Tracks how much inventory is needed based on:
    - Average daily consumption
    - Peak daily consumption
    - Lead time from supplier
    - Safety stock requirements
    """
    __tablename__ = 'inventory_requirements'

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_db_id = Column(String(36), nullable=False, index=True)
    category_id = Column(String(36), ForeignKey('product_categories.id'), nullable=False)

    # Consumption data used for calculation
    average_daily_consumption = Column(Float, nullable=False)
    peak_daily_consumption = Column(Float, nullable=False)
    lead_time_days = Column(Integer, nullable=False)
    unit_type = Column(String(50))

    # Calculated values
    avg_consumption_during_lead_time = Column(Float)  # Avg daily × lead time
    peak_consumption_during_lead_time = Column(Float)  # Peak daily × lead time

    # Inventory levels
    min_inventory_required = Column(Float)  # Reorder point + safety stock
    avg_order_quantity_cases = Column(Float)
    peak_order_quantity_cases = Column(Float)
    recommended_order_quantity_cases = Column(Integer)  # Rounded for ordering

    # Calculation details
    case_quantity = Column(Integer)
    safety_stock = Column(Integer)
    reorder_point = Column(Integer)

    # Metadata
    calculated_at = Column(DateTime, default=datetime.utcnow)
    valid_until = Column(DateTime)  # When to recalculate
    notes = Column(Text)

    # Relationship
    category = relationship("ProductCategory", back_populates="inventory_requirements")

    def __repr__(self):
        return f"<InventoryRequirement(category={self.category_id}, recommend={self.recommended_order_quantity_cases} cases)>"

    def to_dict(self):
        """Convert to dictionary"""
        return {
            'id': self.id,
            'category_id': self.category_id,
            'average_daily_consumption': self.average_daily_consumption,
            'peak_daily_consumption': self.peak_daily_consumption,
            'avg_consumption_during_lead_time': self.avg_consumption_during_lead_time,
            'peak_consumption_during_lead_time': self.peak_consumption_during_lead_time,
            'min_inventory_required': self.min_inventory_required,
            'avg_order_quantity_cases': self.avg_order_quantity_cases,
            'peak_order_quantity_cases': self.peak_order_quantity_cases,
            'recommended_order_quantity_cases': self.recommended_order_quantity_cases,
            'calculated_at': self.calculated_at.isoformat() if self.calculated_at else None,
        }


class InventoryAdjustment(Base):
    """
    Track inventory adjustments and corrections

    Records when inventory is adjusted (received, damaged, returned, etc.)
    """
    __tablename__ = 'inventory_adjustments'

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_db_id = Column(String(36), nullable=False, index=True)
    category_id = Column(String(36), ForeignKey('product_categories.id'), nullable=False)

    adjustment_type = Column(String(100))  # received, damaged, returned, counted
    quantity = Column(Float, nullable=False)
    unit_type = Column(String(50))
    reason = Column(Text)

    adjusted_at = Column(DateTime, default=datetime.utcnow)
    adjusted_by = Column(String(100))  # User who made adjustment

    def __repr__(self):
        return f"<InventoryAdjustment(type={self.adjustment_type}, qty={self.quantity})>"


class ConsumptionHistory(Base):
    """
    Historical consumption data for trend analysis

    Tracks daily consumption by category for forecasting and analysis.
    """
    __tablename__ = 'consumption_history'

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    restaurant_db_id = Column(String(36), nullable=False, index=True)
    category_id = Column(String(36), ForeignKey('product_categories.id'), nullable=False)

    date = Column(String(10), nullable=False, index=True)  # YYYY-MM-DD
    quantity_consumed = Column(Float, nullable=False)
    unit_type = Column(String(50))

    # Day of week for seasonal analysis
    day_of_week = Column(String(10))  # Monday, Tuesday, etc.

    # Additional context
    is_peak_day = Column(Boolean, default=False)
    source = Column(String(50))  # manual_entry, auto_calculated, scan_data
    notes = Column(Text)

    recorded_at = Column(DateTime, default=datetime.utcnow)

    def __repr__(self):
        return f"<ConsumptionHistory(date={self.date}, qty={self.quantity_consumed})>"


if __name__ == "__main__":
    print("Category and Inventory Models defined")
    print("\nModels:")
    print("  - ProductCategory: Extended category with consumption and inventory settings")
    print("  - Product: Individual product associated with category")
    print("  - InventoryRequirement: Calculated inventory needs")
    print("  - InventoryAdjustment: Track inventory changes")
    print("  - ConsumptionHistory: Historical consumption data")
