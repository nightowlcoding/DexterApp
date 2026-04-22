"""
Inventory Requirements Calculator

Calculates optimal inventory levels based on consumption data and supplier lead times.
Uses EOQ (Economic Order Quantity) and safety stock calculations.
"""

import logging
import math
from typing import Dict, List, Any, Optional, Tuple
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)


class InventoryCalculator:
    """
    Calculate inventory requirements based on consumption and supply chain factors.

    Uses industry-standard formulas for:
    - Reorder Point (ROP)
    - Economic Order Quantity (EOQ)
    - Safety Stock
    - Lead Time Demand
    """

    def __init__(self):
        """Initialize the calculator"""
        logger.info("Inventory Calculator initialized")

    def calculate_reorder_point(
        self,
        average_daily_consumption: float,
        lead_time_days: int,
        safety_stock: float = 0
    ) -> float:
        """
        Calculate Reorder Point (ROP)

        ROP = (Average Daily Consumption × Lead Time Days) + Safety Stock

        Args:
            average_daily_consumption: Daily consumption in units
            lead_time_days: Days to receive order from supplier
            safety_stock: Buffer stock to prevent stockouts

        Returns:
            Reorder point in units
        """
        rop = (average_daily_consumption * lead_time_days) + safety_stock
        logger.debug(f"ROP calculated: {rop}")
        return rop

    def calculate_lead_time_demand(
        self,
        average_daily_consumption: float,
        lead_time_days: int
    ) -> float:
        """
        Calculate how much inventory is consumed during lead time

        Lead Time Demand = Average Daily Consumption × Lead Time Days

        Args:
            average_daily_consumption: Daily consumption
            lead_time_days: Lead time from supplier

        Returns:
            Quantity consumed during lead time
        """
        ltd = average_daily_consumption * lead_time_days
        return ltd

    def calculate_safety_stock(
        self,
        average_daily_consumption: float,
        peak_daily_consumption: float,
        lead_time_days: int,
        service_level: float = 0.95
    ) -> float:
        """
        Calculate Safety Stock needed to meet service levels

        Safety Stock accounts for demand variability and supply uncertainty.

        Formula: Safety Stock = (Peak Daily Consumption - Average Daily Consumption) × Lead Time Days

        Args:
            average_daily_consumption: Average daily usage
            peak_daily_consumption: Maximum daily usage
            lead_time_days: Supplier lead time
            service_level: Desired fill rate (0.95 = 95% availability)

        Returns:
            Safety stock quantity
        """
        # Simple method: buffer for peak usage during lead time
        safety_stock = (peak_daily_consumption - average_daily_consumption) * lead_time_days

        logger.debug(f"Safety stock calculated: {safety_stock}")
        return safety_stock

    def calculate_economic_order_quantity(
        self,
        annual_demand: float,
        order_cost: float = 50,
        holding_cost: float = 0.20,
        unit_cost: float = 1.0
    ) -> float:
        """
        Calculate Economic Order Quantity (EOQ)

        EOQ minimizes total inventory cost by balancing ordering and holding costs.

        EOQ = √(2 × D × S / H)
        Where:
          D = Annual demand
          S = Order cost per order
          H = Holding cost per unit per year

        Args:
            annual_demand: Total units needed per year
            order_cost: Cost to place one order ($)
            holding_cost: Cost per unit per year to hold inventory ($)
            unit_cost: Unit cost of item

        Returns:
            Optimal order quantity
        """
        try:
            # EOQ formula
            eoq = math.sqrt((2 * annual_demand * order_cost) / (holding_cost * unit_cost))
            logger.debug(f"EOQ calculated: {eoq}")
            return eoq
        except ZeroDivisionError:
            logger.warning("Invalid parameters for EOQ calculation")
            return 0

    def calculate_daily_requirements(
        self,
        average_daily_consumption: float,
        case_quantity: int,
        days_ahead: int = 7
    ) -> Dict[str, Any]:
        """
        Calculate how many cases needed for next N days

        Args:
            average_daily_consumption: Average daily usage
            case_quantity: Units per case
            days_ahead: How many days to plan for

        Returns:
            Dictionary with daily requirements
        """
        total_needed = average_daily_consumption * days_ahead
        cases_needed = total_needed / case_quantity
        cases_rounded = math.ceil(cases_needed)

        return {
            'days_ahead': days_ahead,
            'total_units_needed': total_needed,
            'cases_needed': cases_needed,
            'cases_rounded_up': cases_rounded,
            'units_per_case': case_quantity,
        }

    def calculate_inventory_requirements_comprehensive(
        self,
        category_name: str,
        average_daily_consumption: float,
        peak_daily_consumption: float,
        case_quantity: int,
        lead_time_days: int,
        reorder_point: int = 0,
        safety_stock: int = 0,
        unit_type: str = 'pieces'
    ) -> Dict[str, Any]:
        """
        Comprehensive inventory requirements calculation

        Calculates all relevant inventory metrics based on consumption data.

        Args:
            category_name: Product category name
            average_daily_consumption: Average daily units used
            peak_daily_consumption: Maximum daily units used
            case_quantity: Units per case from supplier
            lead_time_days: Days to receive order
            reorder_point: Manual override for reorder point
            safety_stock: Manual override for safety stock
            unit_type: Unit of measurement

        Returns:
            Comprehensive dictionary with all requirements
        """
        # Calculate lead time demand
        lead_time_demand = self.calculate_lead_time_demand(
            average_daily_consumption,
            lead_time_days
        )

        # Calculate safety stock if not provided
        if safety_stock == 0:
            safety_stock = self.calculate_safety_stock(
                average_daily_consumption,
                peak_daily_consumption,
                lead_time_days
            )

        # Calculate reorder point if not provided
        if reorder_point == 0:
            reorder_point = self.calculate_reorder_point(
                average_daily_consumption,
                lead_time_days,
                safety_stock
            )

        # Calculate order quantities based on average and peak
        avg_order_units = lead_time_demand + safety_stock
        avg_cases = avg_order_units / case_quantity
        avg_cases_rounded = math.ceil(avg_cases)

        # Peak scenario
        peak_lead_time_demand = peak_daily_consumption * lead_time_days
        peak_order_units = peak_lead_time_demand + safety_stock
        peak_cases = peak_order_units / case_quantity
        peak_cases_rounded = math.ceil(peak_cases)

        # Annual calculations
        annual_consumption = average_daily_consumption * 365
        annual_orders = annual_consumption / (case_quantity * avg_cases_rounded)

        return {
            'category': category_name,
            'unit_type': unit_type,
            'case_quantity': case_quantity,

            # Daily consumption
            'average_daily_consumption': average_daily_consumption,
            'peak_daily_consumption': peak_daily_consumption,
            'lead_time_days': lead_time_days,

            # Lead time calculations
            'units_consumed_during_lead_time_avg': lead_time_demand,
            'units_consumed_during_lead_time_peak': peak_lead_time_demand,

            # Safety and buffer
            'safety_stock': safety_stock,
            'reorder_point': reorder_point,

            # Order quantities
            'recommended_order_qty_avg_scenario': avg_cases_rounded,
            'recommended_order_qty_peak_scenario': peak_cases_rounded,
            'recommended_order_qty_units_avg': avg_order_units,
            'recommended_order_qty_units_peak': peak_order_units,

            # Annual metrics
            'annual_consumption': annual_consumption,
            'annual_orders_avg_scenario': annual_orders,
            'annual_orders_peak_scenario': annual_consumption / (case_quantity * peak_cases_rounded),

            # Timing
            'reorder_frequency_days_avg': 365 / annual_orders if annual_orders > 0 else 365,
            'reorder_frequency_days_peak': 365 / (annual_consumption / (case_quantity * peak_cases_rounded)) if peak_cases_rounded > 0 else 365,

            # Cost metrics (if unit cost provided)
            'avg_case_cost_estimate': avg_cases_rounded,  # In cases
            'peak_case_cost_estimate': peak_cases_rounded,
        }

    def calculate_consumption_forecast(
        self,
        historical_data: List[Tuple[str, float]],  # List of (date, quantity) tuples
        forecast_days: int = 30
    ) -> Dict[str, Any]:
        """
        Forecast future consumption based on historical data

        Args:
            historical_data: List of (date, quantity) tuples
            forecast_days: How many days ahead to forecast

        Returns:
            Forecast data
        """
        if not historical_data:
            logger.warning("No historical data for forecast")
            return {}

        quantities = [q for _, q in historical_data]

        # Calculate statistics
        avg_consumption = sum(quantities) / len(quantities)
        max_consumption = max(quantities)
        min_consumption = min(quantities)

        # Standard deviation for variability
        variance = sum((x - avg_consumption) ** 2 for x in quantities) / len(quantities)
        std_dev = math.sqrt(variance)

        # Simple linear trend
        if len(quantities) > 1:
            trend = (quantities[-1] - quantities[0]) / (len(quantities) - 1)
        else:
            trend = 0

        # Forecast using average + trend
        forecast = []
        for i in range(1, forecast_days + 1):
            forecast_qty = avg_consumption + (trend * i)
            forecast.append({
                'day': i,
                'forecast': max(0, forecast_qty),  # Can't be negative
                'upper_bound': forecast_qty + (2 * std_dev),
                'lower_bound': max(0, forecast_qty - (2 * std_dev)),
            })

        return {
            'historical_average': avg_consumption,
            'historical_max': max_consumption,
            'historical_min': min_consumption,
            'standard_deviation': std_dev,
            'trend': trend,
            'forecast': forecast,
        }

    def generate_ordering_recommendation(
        self,
        category_name: str,
        current_inventory: float,
        reorder_point: float,
        recommended_order_qty_cases: int,
        case_quantity: int
    ) -> Dict[str, Any]:
        """
        Generate ordering recommendation based on current inventory

        Args:
            category_name: Product category
            current_inventory: Current on-hand inventory
            reorder_point: When to order threshold
            recommended_order_qty_cases: How many cases to order
            case_quantity: Units per case

        Returns:
            Ordering recommendation
        """
        should_order = current_inventory <= reorder_point
        days_until_reorder = (current_inventory - reorder_point) / (case_quantity / 30) if case_quantity > 0 else 0

        return {
            'category': category_name,
            'current_inventory': current_inventory,
            'reorder_point': reorder_point,
            'should_order_now': should_order,
            'days_until_reorder_needed': max(0, int(days_until_reorder)),
            'recommended_order_quantity_cases': recommended_order_qty_cases,
            'recommended_order_quantity_units': recommended_order_qty_cases * case_quantity,
            'inventory_after_order': current_inventory + (recommended_order_qty_cases * case_quantity),
        }


# Convenience functions
def create_inventory_calculator() -> InventoryCalculator:
    """Factory function to create calculator"""
    return InventoryCalculator()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    calc = InventoryCalculator()

    # Example: Restaurant's Chicken Wings
    print("\nExample: Chicken Wings Inventory Calculation")
    print("=" * 70)

    requirements = calc.calculate_inventory_requirements_comprehensive(
        category_name="Chicken Wings",
        average_daily_consumption=100,  # 100 orders/day
        peak_daily_consumption=150,      # 150 orders on weekends
        case_quantity=250,               # 250 orders per case
        lead_time_days=2,               # 2 days from supplier
        unit_type="orders"
    )

    print(f"\nCategory: {requirements['category']}")
    print(f"Average daily consumption: {requirements['average_daily_consumption']} {requirements['unit_type']}")
    print(f"Peak daily consumption: {requirements['peak_daily_consumption']} {requirements['unit_type']}")
    print(f"Lead time: {requirements['lead_time_days']} days")
    print(f"\nRecommended order quantities:")
    print(f"  Average scenario: {requirements['recommended_order_qty_avg_scenario']} cases")
    print(f"  Peak scenario: {requirements['recommended_order_qty_peak_scenario']} cases")
    print(f"\nAnnual metrics:")
    print(f"  Annual consumption: {requirements['annual_consumption']:.0f} {requirements['unit_type']}")
    print(f"  Orders per year (avg): {requirements['annual_orders_avg_scenario']:.1f}")
    print(f"  Order frequency: ~every {requirements['reorder_frequency_days_avg']:.0f} days")
