"""
Product Category and Inventory Management CLI

Complete interactive system for:
1. Creating custom product categories
2. Adding products to categories
3. Calculating inventory requirements
4. Managing inventory levels
"""

import logging
from pathlib import Path
from typing import Optional
from utils.category_builder import CategoryBuilder
from utils.inventory_calculator import InventoryCalculator

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class InventoryManagementCLI:
    """Interactive CLI for category and inventory management"""

    def __init__(self):
        """Initialize the CLI"""
        self.category_builder = CategoryBuilder()
        self.inventory_calculator = InventoryCalculator()
        self.categories = {}  # Store created categories
        self.products = {}  # Store products by category

    def main_menu(self) -> None:
        """Main menu loop"""
        while True:
            print("\n" + "="*70)
            print(" "*15 + "PRODUCT & INVENTORY MANAGEMENT")
            print("="*70)
            print("\nMain Menu:")
            print("  1. Create New Category")
            print("  2. View Categories")
            print("  3. Add Product to Category")
            print("  4. Manage Inventory Requirements")
            print("  5. View Inventory Recommendations")
            print("  6. Generate Reports")
            print("  7. Exit")

            choice = input("\nSelect (1-7): ").strip()

            if choice == "1":
                self.create_category()
            elif choice == "2":
                self.view_categories()
            elif choice == "3":
                self.add_product()
            elif choice == "4":
                self.manage_inventory_requirements()
            elif choice == "5":
                self.view_recommendations()
            elif choice == "6":
                self.generate_reports()
            elif choice == "7":
                print("\nGoodbye!")
                break
            else:
                print("\n✗ Invalid selection. Please try again.")

    def create_category(self) -> None:
        """Create a new category"""
        logger.info("Starting category creation")

        config = self.category_builder.build_category_cli()

        self.category_builder.display_summary()

        # Confirm save
        confirm = input("Save this category? (Y/N): ").strip().lower()

        if confirm in ['y', 'yes']:
            self.categories[config.category_name] = config
            print(f"\n✓ Category '{config.category_name}' created successfully!")
            logger.info(f"Category created: {config.category_name}")

            # Offer to calculate requirements immediately
            if input("\nCalculate inventory requirements now? (Y/N): ").strip().lower() in ['y', 'yes']:
                self.calculate_category_requirements(config.category_name)
        else:
            print("\n✗ Category not saved.")

    def view_categories(self) -> None:
        """View all created categories"""
        if not self.categories:
            print("\n✗ No categories created yet.")
            return

        print("\n" + "="*70)
        print(" "*20 + "CREATED CATEGORIES")
        print("="*70 + "\n")

        for i, (name, config) in enumerate(self.categories.items(), 1):
            print(f"{i}. {name}")
            print(f"   Supplier: {config.supplier}")
            print(f"   Unit: {config.unit_type}")
            print(f"   Case Qty: {config.case_quantity}")
            print(f"   Avg Daily: {config.average_daily_consumption} {config.unit_type}")
            print(f"   Storage: {config.storage_location}")
            print()

    def add_product(self) -> None:
        """Add a product to a category"""
        if not self.categories:
            print("\n✗ No categories available. Create a category first.")
            return

        print("\n" + "="*70)
        print("Available categories:")
        category_list = list(self.categories.keys())

        for i, cat in enumerate(category_list, 1):
            print(f"  {i}. {cat}")

        try:
            selection = int(input("\nSelect category (1-" + str(len(category_list)) + "): ")) - 1

            if 0 <= selection < len(category_list):
                category_name = category_list[selection]
                product_name = input(f"Enter product name for {category_name}: ").strip()

                if product_name:
                    if category_name not in self.products:
                        self.products[category_name] = []

                    self.products[category_name].append(product_name)
                    print(f"\n✓ Product '{product_name}' added to {category_name}")
                    logger.info(f"Product added: {product_name} -> {category_name}")
                else:
                    print("\n✗ Product name cannot be empty.")
            else:
                print("\n✗ Invalid selection.")

        except ValueError:
            print("\n✗ Please enter a valid number.")

    def manage_inventory_requirements(self) -> None:
        """Manage inventory requirements for categories"""
        if not self.categories:
            print("\n✗ No categories available.")
            return

        print("\n" + "="*70)
        print("Select category to manage inventory requirements:")

        category_list = list(self.categories.keys())

        for i, cat in enumerate(category_list, 1):
            print(f"  {i}. {cat}")

        try:
            selection = int(input("\nSelect (1-" + str(len(category_list)) + "): ")) - 1

            if 0 <= selection < len(category_list):
                category_name = category_list[selection]
                self.calculate_category_requirements(category_name)
            else:
                print("\n✗ Invalid selection.")

        except ValueError:
            print("\n✗ Please enter a valid number.")

    def calculate_category_requirements(self, category_name: str) -> None:
        """Calculate inventory requirements for a category"""
        if category_name not in self.categories:
            print(f"\n✗ Category '{category_name}' not found.")
            return

        config = self.categories[category_name]

        print("\n" + "="*70)
        print(f"Calculating Inventory Requirements for: {category_name}")
        print("="*70 + "\n")

        requirements = self.inventory_calculator.calculate_inventory_requirements_comprehensive(
            category_name=category_name,
            average_daily_consumption=config.average_daily_consumption,
            peak_daily_consumption=config.peak_daily_consumption,
            case_quantity=config.case_quantity,
            lead_time_days=config.lead_time_days,
            reorder_point=config.reorder_point,
            safety_stock=config.safety_stock,
            unit_type=config.unit_type
        )

        self._display_requirements(requirements)

        # Store for later reference
        if 'requirements' not in self.__dict__:
            self.requirements = {}
        self.requirements[category_name] = requirements

    def _display_requirements(self, requirements: dict) -> None:
        """Display inventory requirements nicely"""
        print(f"Category: {requirements['category']}")
        print(f"Unit Type: {requirements['unit_type']}")
        print(f"Case Quantity: {requirements['case_quantity']}")

        print(f"\nConsumption Patterns:")
        print(f"  Average daily: {requirements['average_daily_consumption']:.1f} {requirements['unit_type']}")
        print(f"  Peak daily: {requirements['peak_daily_consumption']:.1f} {requirements['unit_type']}")
        print(f"  Lead time: {requirements['lead_time_days']} days")

        print(f"\nInventory Metrics:")
        print(f"  Safety stock: {requirements['safety_stock']:.0f} {requirements['unit_type']}")
        print(f"  Reorder point: {requirements['reorder_point']:.0f} {requirements['unit_type']}")
        print(f"  Units consumed during lead time (avg): {requirements['units_consumed_during_lead_time_avg']:.0f}")
        print(f"  Units consumed during lead time (peak): {requirements['units_consumed_during_lead_time_peak']:.0f}")

        print(f"\nRecommended Order Quantities:")
        print(f"  Average scenario: {requirements['recommended_order_qty_avg_scenario']} cases")
        print(f"                    ({requirements['recommended_order_qty_units_avg']:.0f} {requirements['unit_type']})")
        print(f"  Peak scenario: {requirements['recommended_order_qty_peak_scenario']} cases")
        print(f"                 ({requirements['recommended_order_qty_units_peak']:.0f} {requirements['unit_type']})")

        print(f"\nAnnual Estimates:")
        print(f"  Total annual consumption: {requirements['annual_consumption']:.0f} {requirements['unit_type']}")
        print(f"  Orders per year: {requirements['annual_orders_avg_scenario']:.1f}")
        print(f"  Order frequency: ~every {requirements['reorder_frequency_days_avg']:.0f} days")

    def view_recommendations(self) -> None:
        """View ordering recommendations"""
        if not hasattr(self, 'requirements') or not self.requirements:
            print("\n✗ No inventory requirements calculated. Calculate them first.")
            return

        print("\n" + "="*70)
        print(" "*20 + "INVENTORY RECOMMENDATIONS")
        print("="*70 + "\n")

        print("Based on average daily consumption patterns:\n")

        for category_name, reqs in self.requirements.items():
            print(f"{category_name}:")
            print(f"  → Order {reqs['recommended_order_qty_avg_scenario']} cases")
            print(f"  → (~every {reqs['reorder_frequency_days_avg']:.0f} days)")
            print()

    def generate_reports(self) -> None:
        """Generate reports"""
        if not self.categories:
            print("\n✗ No data to report on.")
            return

        print("\n" + "="*70)
        print(" "*25 + "CATEGORY REPORT")
        print("="*70 + "\n")

        print(f"Total Categories: {len(self.categories)}")

        if self.products:
            total_products = sum(len(prods) for prods in self.products.values())
            print(f"Total Products: {total_products}\n")

            for category, products in self.products.items():
                print(f"{category}: {len(products)} products")

        print("\n" + "="*70)
        print("Report Summary:")
        print("="*70)

        for category_name, config in self.categories.items():
            print(f"\n{category_name}")
            print(f"  Supplier: {config.supplier}")
            print(f"  Lead Time: {config.lead_time_days} days")
            print(f"  Daily Consumption: {config.average_daily_consumption} {config.unit_type}")

            if category_name in self.requirements:
                reqs = self.requirements[category_name]
                print(f"  → Order: {reqs['recommended_order_qty_avg_scenario']} cases")


def main():
    """Main entry point"""
    print("\n" + "="*70)
    print(" "*10 + "PRODUCT MIX - INVENTORY MANAGEMENT SYSTEM")
    print("="*70 + "\n")

    print("This system helps you:")
    print("  ✓ Create custom product categories")
    print("  ✓ Track products in each category")
    print("  ✓ Calculate inventory requirements")
    print("  ✓ Generate ordering recommendations")
    print("  ✓ Plan inventory based on consumption\n")

    cli = InventoryManagementCLI()
    cli.main_menu()


if __name__ == "__main__":
    main()
