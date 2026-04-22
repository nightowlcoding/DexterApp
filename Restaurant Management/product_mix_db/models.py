from dataclasses import dataclass, asdict
from typing import Optional, List
from datetime import datetime, date


@dataclass
class ProductRecord:
    """Product information"""
    product_id: int
    product_name: str
    category_id: int
    category_name: str
    multiplier: float
    is_active: bool


@dataclass
class DailyMixRecord:
    """Single day's product mix data"""
    mix_id: int
    date: str
    product_name: str
    category_name: str
    quantity_sold: float
    revenue: Optional[float] = None
    cost: Optional[float] = None
    unit_price: Optional[float] = None


@dataclass
class TrendAnalysis:
    """Product trend information"""
    product_id: int
    product_name: str
    category_name: str
    total_quantity: float
    total_revenue: Optional[float]
    sales_days: int
    rank: int


@dataclass
class CategorySummary:
    """Category-level summary"""
    category_id: int
    category_name: str
    days_with_sales: int
    total_quantity: float
    total_revenue: Optional[float]
    avg_daily_quantity: float
    max_daily_quantity: float
    min_daily_quantity: float


@dataclass
class ImportRunResult:
    """Result of a bulk import operation"""
    import_id: int
    filename: str
    imported_count: int
    error_count: int
    error_details: Optional[List[str]] = None
    import_date: Optional[str] = None

    def to_dict(self):
        return asdict(self)


@dataclass
class BulkImportRequest:
    """Request for bulk import"""
    files: List[bytes]
    location_id: Optional[str] = None


@dataclass
class ImportHistory:
    """Import run history entry"""
    import_id: int
    import_date: str
    filename: str
    num_records_imported: int
    num_errors: int
    success_rate: Optional[float] = None

    @classmethod
    def from_db_row(cls, row: dict):
        """Create from database row"""
        success_rate = None
        if row['num_records_imported']:
            total = row['num_records_imported'] + row['num_errors']
            success_rate = (row['num_records_imported'] / total * 100) if total > 0 else 0

        return cls(
            import_id=row['import_id'],
            import_date=row['import_date'],
            filename=row['filename'],
            num_records_imported=row['num_records_imported'],
            num_errors=row['num_errors'],
            success_rate=success_rate
        )
