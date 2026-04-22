import pandas as pd
import openpyxl
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from datetime import datetime
import logging
import re

logger = logging.getLogger(__name__)


# Product categories and multipliers from productmixextraction.py
PRODUCT_CATEGORIES_CONFIG = {
    "Chicken Wings": {
        "items": {
            "Side Kick Wings 5 Piece": 5,
            "6pc Wings w Fries": 6,
            "10pc Wings w Fries": 10,
            "16pc  Wings": 16,
            "SideKick of Wings": 5,
            "8 Wings & 8 O-Rings": 8,
            "10 Wings": 10,
            "15 Wings": 15,
            "20 Wings": 20
        },
        "case_quantity": 250
    },
    "Beef Cutlets": {
        "items": {
            "Steak Finger Basket": 1,
            "Chicken Fried Steak": 1,
        },
        "case_quantity": 28
    },
    "Chicken Boneless": {
        "items": {
            "6pc Boneless": 6,
            "12pc Boneless": 12,
            "Chicken Strip Basket (4)": 4,
            "Grilled Chicken Tater": 4,
            "Crispy Chicken Tater": 4,
            "Boneless Wing Tater": 4,
            "Chicken & Mushroom": 4,
            "Grilled Chicken Salad": 4,
            "Crispy Chicken Salad": 4,
            "Chicken Tacos": 4,
            "3PC Chicken Strips w Fries": 3,
            "6 Boneless Wings & Fries": 6,
            "Crispy Chicken Baked Potato": 4,
            "Grilled Chicken SALAD": 4,
            "Kid's Boneless": 4,
            "Kids Chicken Strip (3)": 3
        },
        "case_quantity": 40,
        "is_weight_based": True,
        "oz_per_piece": 1.3
    },
    "Chicken Breast 6oz": {
        "items": {
            "Chicken Fried Chicken": 1,
            "Grilled Chicken Sandwich": 1,
            "Crispy Chicken Sandwich": 1,
            "Spicy Buffalo Chicken Sandwich": 1,
            "Deluxe Chicken Sandwich": 1,
            "Add Extra Chicken": 1
        },
        "case_quantity": 53
    },
    "Burger Patties": {
        "items": {
            "Big House Burger": 1,
            "Double Burger": 2,
            "Triple Burger": 3,
            "Bigun' (4)": 4,
            "Burger A La Mexicana": 2,
            "Chili Cheese Burger": 1,
            "Green Chili Burger": 1,
            "Fire Burger": 2,
            "Brunch Burger": 2,
            "Deluxe Burger": 1,
            "Single Burger w Fries": 1,
            "Burger A La Mexicana -- Single": 1,
            "Chili Cheese Burger -- Single": 1,
            "Green Chili Burger -- Single": 1,
            "Fire Burger -- Single": 1,
            "Brunch Burger -- Single": 1,
            "Patty Melt": 1,
            "Hamburger Patty Solo": 1,
            "Taco Salad": 2,
            "Beef Tacos": 1,
            "Cheddar Jala Hamburger Steak": 2,
            "Mushroom Swiss Hamburger Steak": 2,
            "Jalapeno Cheddar HBS Lunch": 1.5,
            "Kid's Burger": 0.5,
        },
        "case_quantity": 40,
        "is_weight_based": True,
        "oz_per_piece": 5.28
    },
    "Ribeye Roll": {
        "items": {
            "Ribeye Tater": 1,
            "Ribeye Salad": 1,
            "Ribeye Sandwich": 1,
            "Side of RIbeye": 1,
        },
        "case_quantity": 70,
        "is_weight_based": True,
        "oz_per_piece": 8
    },
    "Shrimp 41 - 50 (Small)": {
        "items": {
            "Grilled Shrimp Tater": 16,
            "Seafood Po'boy": 6,
            "Shrimp Tacos (4)": 16,
            "Buffalo Fried Shrimp Tater": 16,
            "Grilled Shrimp Salad": 16,
            "Extra Small Shrimp": 16,
            "Shrimp Po' Boy": 16,
        },
        "case_quantity": 460
    },
    "Shrimp 16 - 20 (Large)": {
        "items": {
            "Fish (1) & Shrimp (5) Platter": 5,
            "Shrimp Platter (10)": 10,
            "Extra Jumbo Shrimp Each": 1,
            "(6)Fried Shrimp Platter Lunch": 6,
        },
        "case_quantity": 180
    },
    "Catfish": {
        "items": {
            "Catfish Platter (2)": 2,
            "Fish (1) & Shrimp (5) Platter": 1,
            "Fish Sandwich": 1,
            "Seafood Po'boy": 1,
            "Fish Tacos (4)": 1,
        },
        "case_quantity": 48
    },
    "Philly Beef": {
        "items": {
            "Philly Cheese Tater": 2,
            "BBQ Philly Steak Tater": 2,
            "Texas Philly Sandwich": 2,
            "Deluxe Philly Sandwich": 2,
        },
        "case_quantity": 40
    },
    "40ct Baked Potatoes": {
        "items": {
            "Cheddar Bacon Wedges": 1,
            "Classic Baked Tater": 1,
            "Grilled Chicken Tater": 1,
            "Crispy Chicken Tater": 1,
            "Buffalo Fried Shrimp Tater": 1,
            "Grilled Shrimp Tater": 1,
            "Veggie Delight Tater": 1,
            "BBQ Philly Steak Tater": 1,
            "Chicken & Mushroom Tater": 1,
            "Deluxe Baked Tater": 1,
            "Crispy Chicken Baked Potato": 1,
        },
        "case_quantity": 40
    },
    "Hot Dogs": {
        "items": {
            "Hot Dog Kids w/ fries": 1,
            "Single Hot Dog Meal": 1,
            "Double Hot Dog Meal": 1,
        },
        "case_quantity": 50
    },
}


class ExcelImportHandler:
    """Handles bulk import of product mix data from Excel files"""

    def __init__(self):
        self.errors = []
        self.processed_records = []

    def parse_excel_file(self, file_path: str, date_str: Optional[str] = None) -> List[Dict]:
        """
        Parse Excel file and extract product mix data

        Args:
            file_path: Path to Excel file
            date_str: Override date (YYYY-MM-DD format), otherwise extract from filename

        Returns:
            List of records with format: {date, category_id, product_name, quantity_sold, ...}
        """
        self.errors = []
        self.processed_records = []

        try:
            # Determine date
            if not date_str:
                date_str = self._extract_date_from_filename(file_path)

            if not date_str:
                self.errors.append(f"Could not determine date from filename: {Path(file_path).name}")
                return []

            # Read Excel file
            df = pd.read_excel(file_path)

            if df.empty:
                self.errors.append(f"File is empty: {Path(file_path).name}")
                return []

            # Process each sheet and look for products
            records = self._extract_products_from_df(df, date_str)

            return records

        except Exception as e:
            error_msg = f"Error parsing {Path(file_path).name}: {str(e)}"
            self.errors.append(error_msg)
            logger.error(error_msg)
            return []

    def parse_multiple_files(self, file_paths: List[str]) -> Tuple[List[Dict], List[str]]:
        """
        Parse multiple Excel files for bulk import

        Args:
            file_paths: List of file paths

        Returns:
            Tuple of (all_records, errors)
        """
        all_records = []
        all_errors = []

        for file_path in file_paths:
            records = self.parse_excel_file(file_path)
            all_records.extend(records)
            all_errors.extend(self.errors)

        return all_records, all_errors

    def _extract_date_from_filename(self, file_path: str) -> Optional[str]:
        """Extract date from filename (expects YYYY-MM-DD format in filename)"""
        filename = Path(file_path).stem

        # Try to find YYYY-MM-DD pattern
        match = re.search(r'(\d{4})-(\d{2})-(\d{2})', filename)
        if match:
            return match.group(0)

        # Try alternative formats: YYYYMMDD or MM-DD-YYYY
        match = re.search(r'(\d{4})(\d{2})(\d{2})', filename)
        if match:
            return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"

        return None

    def _extract_products_from_df(self, df: pd.DataFrame, date_str: str) -> List[Dict]:
        """Extract products from DataFrame using category mappings"""
        records = []

        # Normalize column names
        df.columns = [str(col).strip().lower() for col in df.columns]

        # Try to find item name and qty columns (like productmixextraction.py uses)
        item_col_idx = None
        qty_col_idx = None

        # Column H (index 7) is item name, Column N (index 13) is qty sold
        try:
            if len(df.columns) > 13:
                item_col_idx = 7
                qty_col_idx = 13
        except:
            pass

        if item_col_idx is None or qty_col_idx is None:
            logger.warning("Could not identify item/qty columns, trying column name matching")
            return records

        # Extract items and quantities
        item_column = df.iloc[:, item_col_idx]
        qty_column = df.iloc[:, qty_col_idx]

        # Iterate through each category and find matching items
        for category_name, category_config in PRODUCT_CATEGORIES_CONFIG.items():
            items_mapping = category_config['items']

            for item_name, multiplier in items_mapping.items():
                # Search for item in item column
                for idx, cell_value in enumerate(item_column):
                    if pd.notna(cell_value) and item_name.lower() in str(cell_value).lower():
                        try:
                            qty_sold = qty_column.iloc[idx]

                            # Handle NaN and non-numeric values
                            if pd.isna(qty_sold):
                                qty_sold = 0
                            else:
                                qty_sold = float(qty_sold)

                            if qty_sold > 0:  # Only add if quantity > 0
                                records.append({
                                    'date': date_str,
                                    'category_name': category_name,
                                    'category_id': None,  # Will be populated by DB layer
                                    'product_name': item_name,
                                    'multiplier': multiplier,
                                    'quantity_sold': qty_sold
                                })

                        except Exception as e:
                            logger.warning(f"Error processing row {idx}: {e}")

        return records

    def parse_excel_from_bytes(self, file_bytes: bytes, filename: str,
                               date_str: Optional[str] = None) -> List[Dict]:
        """
        Parse Excel data from bytes (for web uploads)

        Args:
            file_bytes: File content as bytes
            filename: Original filename
            date_str: Optional override date

        Returns:
            List of parsed records
        """
        from io import BytesIO

        try:
            df = pd.read_excel(BytesIO(file_bytes))

            if not date_str:
                date_str = self._extract_date_from_filename(filename)

            if not date_str:
                self.errors.append(f"Could not determine date from filename: {filename}")
                return []

            records = self._extract_products_from_df(df, date_str)
            return records

        except Exception as e:
            error_msg = f"Error parsing {filename}: {str(e)}"
            self.errors.append(error_msg)
            logger.error(error_msg)
            return []


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    # Test the import handler
    handler = ExcelImportHandler()

    print("Import handler initialized with categories:")
    for category in PRODUCT_CATEGORIES_CONFIG.keys():
        print(f"  - {category}")
