"""
Category Builder Module

Interactive system for creating product categories with customized configurations.
Guides users through questions to build category specifications.
"""

import logging
from typing import Dict, Any, List, Optional
from dataclasses import dataclass
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class CategoryConfig:
    """Category configuration data class"""
    category_name: str
    description: str
    case_quantity: int
    is_weight_based: bool
    oz_per_piece: Optional[float] = None
    unit_type: str = "pieces"  # pieces, lbs, oz, gallons
    storage_location: Optional[str] = None
    supplier: Optional[str] = None
    lead_time_days: int = 0
    reorder_point: int = 0
    safety_stock: int = 0
    average_daily_consumption: float = 0.0
    peak_daily_consumption: float = 0.0
    shelf_life_days: Optional[int] = None
    temperature_controlled: bool = False
    notes: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary"""
        return {
            'category_name': self.category_name,
            'description': self.description,
            'case_quantity': self.case_quantity,
            'is_weight_based': self.is_weight_based,
            'oz_per_piece': self.oz_per_piece,
            'unit_type': self.unit_type,
            'storage_location': self.storage_location,
            'supplier': self.supplier,
            'lead_time_days': self.lead_time_days,
            'reorder_point': self.reorder_point,
            'safety_stock': self.safety_stock,
            'average_daily_consumption': self.average_daily_consumption,
            'peak_daily_consumption': self.peak_daily_consumption,
            'shelf_life_days': self.shelf_life_days,
            'temperature_controlled': self.temperature_controlled,
            'notes': self.notes,
        }


class CategoryBuilder:
    """
    Interactive category builder that guides users through creating new product categories.

    Asks structured questions to gather all necessary information.
    """

    def __init__(self):
        """Initialize the category builder"""
        self.config = None
        logger.info("Category Builder initialized")

    def build_category_cli(self) -> CategoryConfig:
        """
        Interactive CLI-based category builder

        Guides user through questions to build a complete category configuration

        Returns:
            CategoryConfig with all settings
        """
        print("\n" + "="*70)
        print(" "*20 + "CREATE NEW CATEGORY")
        print("="*70 + "\n")

        # Basic Information
        print("SECTION 1: Basic Information")
        print("-" * 70)

        category_name = self._get_input(
            "Category Name (e.g., 'Chicken Wings', 'Beef Cutlets'): ",
            required=True
        )

        description = self._get_input(
            "Description (what products are in this category): ",
            required=True
        )

        # Unit Configuration
        print("\n\nSECTION 2: Unit Configuration")
        print("-" * 70)

        unit_type = self._get_choice(
            "How are items measured?",
            ["pieces", "pounds (lbs)", "ounces (oz)", "gallons"],
            "Unit Type"
        )

        is_weight_based = unit_type in ["pounds (lbs)", "ounces (oz)"]

        if is_weight_based and unit_type == "pieces":
            oz_per_piece = self._get_float_input(
                "Weight per piece (oz): ",
                min_val=0.1
            )
        else:
            oz_per_piece = None

        case_quantity = self._get_int_input(
            f"Quantity per case ({unit_type}): ",
            min_val=1
        )

        # Supplier Information
        print("\n\nSECTION 3: Supplier Information")
        print("-" * 70)

        supplier = self._get_input(
            "Supplier Name (e.g., 'US Foods', 'Sysco'): ",
            required=True
        )

        lead_time_days = self._get_int_input(
            "Lead Time (days to receive order): ",
            min_val=0,
            default=2
        )

        # Storage & Handling
        print("\n\nSECTION 4: Storage & Handling")
        print("-" * 70)

        storage_location = self._get_input(
            "Storage Location (e.g., 'Freezer', 'Dry Storage', 'Walk-in'): ",
            required=True
        )

        temperature_controlled = self._get_yes_no(
            "Does this require temperature control? (Y/N): "
        )

        shelf_life_days = None
        if temperature_controlled or self._get_yes_no(
            "Does this product have a shelf life limit? (Y/N): "
        ):
            shelf_life_days = self._get_int_input(
                "Shelf Life (days): ",
                min_val=1
            )

        # Consumption Data
        print("\n\nSECTION 5: Consumption Requirements")
        print("-" * 70)
        print("These numbers help calculate inventory needs")

        average_daily_consumption = self._get_float_input(
            f"Average Daily Consumption ({unit_type}): ",
            min_val=0.0,
            default=0.0
        )

        peak_daily_consumption = self._get_float_input(
            f"Peak Daily Consumption ({unit_type}) (e.g., Saturdays): ",
            min_val=average_daily_consumption,
            default=average_daily_consumption
        )

        # Reorder Logic
        print("\n\nSECTION 6: Reorder Logic")
        print("-" * 70)
        print("These help determine when and how much to order")

        reorder_point = self._get_int_input(
            f"Reorder Point (when to order) ({unit_type}): ",
            min_val=0
        )

        safety_stock = self._get_int_input(
            f"Safety Stock (minimum to keep) ({unit_type}): ",
            min_val=0
        )

        # Additional Notes
        print("\n\nSECTION 7: Additional Notes")
        print("-" * 70)

        notes = self._get_input(
            "Any special notes or requirements (optional): ",
            required=False
        )

        # Create config
        self.config = CategoryConfig(
            category_name=category_name,
            description=description,
            case_quantity=case_quantity,
            is_weight_based=is_weight_based,
            oz_per_piece=oz_per_piece,
            unit_type=unit_type.split()[0],  # Extract just the unit
            storage_location=storage_location,
            supplier=supplier,
            lead_time_days=lead_time_days,
            reorder_point=reorder_point,
            safety_stock=safety_stock,
            average_daily_consumption=average_daily_consumption,
            peak_daily_consumption=peak_daily_consumption,
            shelf_life_days=shelf_life_days,
            temperature_controlled=temperature_controlled,
            notes=notes
        )

        return self.config

    def build_category_from_dict(self, data: Dict[str, Any]) -> CategoryConfig:
        """
        Create category from dictionary (for API/programmatic use)

        Args:
            data: Dictionary with category configuration

        Returns:
            CategoryConfig
        """
        self.config = CategoryConfig(**data)
        return self.config

    def display_summary(self) -> None:
        """Display summary of created category"""
        if not self.config:
            logger.error("No category created yet")
            return

        print("\n" + "="*70)
        print(" "*20 + "CATEGORY SUMMARY")
        print("="*70 + "\n")

        print(f"Category Name:           {self.config.category_name}")
        print(f"Description:             {self.config.description}")
        print(f"Unit Type:               {self.config.unit_type}")
        print(f"Case Quantity:           {self.config.case_quantity} {self.config.unit_type}")

        if self.config.oz_per_piece:
            print(f"Weight per Piece:        {self.config.oz_per_piece} oz")

        print(f"\nSupplier:                {self.config.supplier}")
        print(f"Lead Time:               {self.config.lead_time_days} days")

        print(f"\nStorage Location:        {self.config.storage_location}")
        print(f"Temperature Controlled:  {'Yes' if self.config.temperature_controlled else 'No'}")

        if self.config.shelf_life_days:
            print(f"Shelf Life:              {self.config.shelf_life_days} days")

        print(f"\nAverage Daily Use:       {self.config.average_daily_consumption} {self.config.unit_type}")
        print(f"Peak Daily Use:          {self.config.peak_daily_consumption} {self.config.unit_type}")

        print(f"\nReorder Point:           {self.config.reorder_point} {self.config.unit_type}")
        print(f"Safety Stock:            {self.config.safety_stock} {self.config.unit_type}")

        if self.config.notes:
            print(f"\nNotes:                   {self.config.notes}")

        print("\n" + "="*70 + "\n")

    def calculate_inventory_requirements(self) -> Dict[str, Any]:
        """
        Calculate inventory requirements based on consumption data

        Returns:
            Dictionary with inventory calculations
        """
        if not self.config:
            logger.error("No category configured")
            return {}

        conf = self.config

        # Calculate requirements based on consumption and lead time
        avg_consumption_during_lead_time = conf.average_daily_consumption * conf.lead_time_days
        peak_consumption_during_lead_time = conf.peak_daily_consumption * conf.lead_time_days

        # Minimum inventory to maintain
        min_inventory = conf.reorder_point + conf.safety_stock

        # Cases needed
        avg_cases_needed = avg_consumption_during_lead_time / conf.case_quantity
        peak_cases_needed = peak_consumption_during_lead_time / conf.case_quantity

        import math
        avg_cases_rounded = math.ceil(avg_cases_needed)
        peak_cases_rounded = math.ceil(peak_cases_needed)

        return {
            'category': conf.category_name,
            'unit_type': conf.unit_type,
            'case_quantity': conf.case_quantity,
            'average_daily_consumption': conf.average_daily_consumption,
            'peak_daily_consumption': conf.peak_daily_consumption,
            'lead_time_days': conf.lead_time_days,
            'avg_consumption_during_lead_time': avg_consumption_during_lead_time,
            'peak_consumption_during_lead_time': peak_consumption_during_lead_time,
            'min_inventory': min_inventory,
            'avg_cases_needed': avg_cases_needed,
            'avg_cases_rounded': avg_cases_rounded,
            'peak_cases_needed': peak_cases_needed,
            'peak_cases_rounded': peak_cases_rounded,
            'recommended_order_quantity': peak_cases_rounded,
        }

    # Helper methods for user input
    @staticmethod
    def _get_input(prompt: str, required: bool = False, default: str = "") -> str:
        """Get string input from user"""
        while True:
            value = input(prompt).strip()

            if not value:
                if required:
                    print("  ✗ This field is required")
                    continue
                else:
                    return default

            return value

    @staticmethod
    def _get_int_input(prompt: str, min_val: int = None, max_val: int = None,
                       default: int = None) -> int:
        """Get integer input from user"""
        while True:
            try:
                value = input(prompt).strip()

                if not value:
                    if default is not None:
                        return default
                    raise ValueError("Value required")

                value = int(value)

                if min_val is not None and value < min_val:
                    print(f"  ✗ Must be at least {min_val}")
                    continue

                if max_val is not None and value > max_val:
                    print(f"  ✗ Must be at most {max_val}")
                    continue

                return value

            except ValueError:
                print("  ✗ Please enter a valid number")

    @staticmethod
    def _get_float_input(prompt: str, min_val: float = None, max_val: float = None,
                         default: float = None) -> float:
        """Get float input from user"""
        while True:
            try:
                value = input(prompt).strip()

                if not value:
                    if default is not None:
                        return default
                    raise ValueError("Value required")

                value = float(value)

                if min_val is not None and value < min_val:
                    print(f"  ✗ Must be at least {min_val}")
                    continue

                if max_val is not None and value > max_val:
                    print(f"  ✗ Must be at most {max_val}")
                    continue

                return value

            except ValueError:
                print("  ✗ Please enter a valid number")

    @staticmethod
    def _get_choice(prompt: str, choices: List[str], label: str = "") -> str:
        """Get choice from multiple options"""
        print(f"\n{prompt}")
        for i, choice in enumerate(choices, 1):
            print(f"  {i}. {choice}")

        while True:
            try:
                selection = input(f"Select (1-{len(choices)}): ").strip()
                index = int(selection) - 1

                if 0 <= index < len(choices):
                    return choices[index]
                else:
                    print("  ✗ Invalid selection")

            except ValueError:
                print("  ✗ Please enter a valid number")

    @staticmethod
    def _get_yes_no(prompt: str) -> bool:
        """Get yes/no response"""
        while True:
            response = input(prompt).strip().lower()
            if response in ['y', 'yes']:
                return True
            elif response in ['n', 'no']:
                return False
            else:
                print("  ✗ Please enter Y or N")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    # Test the builder
    builder = CategoryBuilder()

    # Interactive mode
    config = builder.build_category_cli()

    # Show summary
    builder.display_summary()

    # Calculate requirements
    requirements = builder.calculate_inventory_requirements()
    print("\nInventory Requirements:")
    print(f"  Average cases per order: {requirements['avg_cases_rounded']}")
    print(f"  Peak cases per order: {requirements['peak_cases_rounded']}")
    print(f"  Recommended order qty: {requirements['recommended_order_quantity']} cases")
