
from pathlib import Path
import pandas as pd
import numpy as np

# ============================================================
# STOCKPILOT AI - INVENTORY INTELLIGENCE ENGINE
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

FORECAST_FILE = (
    ROOT / "data/processed/demand_forecasts_v1/"
    "28_day_demand_forecasts.parquet"
)

OUTPUT_DIR = ROOT / "data/processed/inventory_recommendations_v1"
OUTPUT_FILE = OUTPUT_DIR / "inventory_recommendations.parquet"

REPORT_DIR = ROOT / "reports"
REPORT_FILE = REPORT_DIR / "inventory_recommendation_report.txt"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

# ============================================================
# SIMULATION ASSUMPTIONS
# ============================================================

LEAD_TIME_DAYS = 7
REVIEW_PERIOD_DAYS = 14
SERVICE_LEVEL_Z = 1.645

MIN_STOCK_COVER_DAYS = 3
MAX_STOCK_COVER_DAYS = 21

RANDOM_SEED = 42

print("=" * 75)
print("STOCKPILOT AI - INVENTORY INTELLIGENCE ENGINE")
print("=" * 75)

print("\n========== INVENTORY ASSUMPTIONS ==========")
print(f"Supplier lead time       : {LEAD_TIME_DAYS} days")
print(f"Inventory review period  : {REVIEW_PERIOD_DAYS} days")
print(f"Service level            : 95%")
print(f"Simulated stock coverage : {MIN_STOCK_COVER_DAYS}-{MAX_STOCK_COVER_DAYS} days")

# ============================================================
# INPUT VALIDATION
# ============================================================

if not FORECAST_FILE.exists():
    raise FileNotFoundError(
        f"Forecast file not found: {FORECAST_FILE}"
    )

# ============================================================
# LOAD FORECAST DATA
# ============================================================

print("\n========== LOADING DEMAND FORECASTS ==========")

forecast_df = pd.read_parquet(FORECAST_FILE)

required_columns = {
    "item_id",
    "store_id",
    "forecast_date",
    "predicted_units",
    "sell_price"
}

missing_columns = required_columns - set(forecast_df.columns)

if missing_columns:
    raise ValueError(
        f"Missing required columns: {missing_columns}"
    )

forecast_df["forecast_date"] = pd.to_datetime(
    forecast_df["forecast_date"]
)

forecast_df["predicted_units"] = pd.to_numeric(
    forecast_df["predicted_units"],
    errors="coerce"
)

forecast_df["sell_price"] = pd.to_numeric(
    forecast_df["sell_price"],
    errors="coerce"
)

if forecast_df["predicted_units"].isna().any():
    raise ValueError("Missing predicted demand detected.")

if (forecast_df["predicted_units"] < 0).any():
    raise ValueError("Negative demand predictions detected.")

print(f"Forecast records : {len(forecast_df):,}")
print(f"Products         : {forecast_df['item_id'].nunique():,}")
print(f"Stores           : {forecast_df['store_id'].nunique():,}")
print(f"Forecast dates   : {forecast_df['forecast_date'].nunique()}")

# ============================================================
# CALCULATE PRODUCT-STORE DEMAND STATISTICS
# ============================================================

print("\n========== CALCULATING DEMAND STATISTICS ==========")

forecast_df["forecast_revenue"] = (
    forecast_df["predicted_units"] *
    forecast_df["sell_price"]
)

grouped = forecast_df.groupby(
    ["item_id", "store_id"],
    as_index=False
).agg(
    forecast_28_day_demand=("predicted_units", "sum"),
    average_daily_demand=("predicted_units", "mean"),
    daily_demand_std=("predicted_units", "std"),
    forecast_revenue=("forecast_revenue", "sum"),
    average_sell_price=("sell_price", "mean"),
    forecast_days=("forecast_date", "nunique")
)

grouped["daily_demand_std"] = (
    grouped["daily_demand_std"].fillna(0)
)

grouped["daily_demand_std"] = (
    grouped["daily_demand_std"].clip(lower=0)
)

# ============================================================
# CALCULATE SAFETY STOCK AND REORDER POINT
# ============================================================

print("\n========== CALCULATING REORDER PARAMETERS ==========")

grouped["lead_time_demand"] = (
    grouped["average_daily_demand"] *
    LEAD_TIME_DAYS
)

grouped["safety_stock"] = (
    SERVICE_LEVEL_Z *
    grouped["daily_demand_std"] *
    np.sqrt(LEAD_TIME_DAYS)
)

grouped["reorder_point"] = (
    grouped["lead_time_demand"] +
    grouped["safety_stock"]
)

grouped["target_stock_level"] = (
    grouped["average_daily_demand"] *
    (LEAD_TIME_DAYS + REVIEW_PERIOD_DAYS)
    + grouped["safety_stock"]
)

# ============================================================
# GENERATE SIMULATED CURRENT INVENTORY
# ============================================================

print("\n========== SIMULATING CURRENT INVENTORY ==========")

rng = np.random.default_rng(RANDOM_SEED)

simulated_cover_days = rng.integers(
    MIN_STOCK_COVER_DAYS,
    MAX_STOCK_COVER_DAYS + 1,
    size=len(grouped)
)

grouped["simulated_stock_cover_days"] = simulated_cover_days

grouped["simulated_on_hand_inventory"] = (
    grouped["average_daily_demand"] *
    grouped["simulated_stock_cover_days"]
)

# ============================================================
# CALCULATE REORDER QUANTITIES
# ============================================================

print("\n========== GENERATING REORDER RECOMMENDATIONS ==========")

grouped["suggested_reorder_quantity"] = np.ceil(
    np.maximum(
        0,
        grouped["target_stock_level"] -
        grouped["simulated_on_hand_inventory"]
    )
).astype("int64")

grouped["inventory_status"] = np.select(
    [
        grouped["simulated_on_hand_inventory"]
        <= grouped["reorder_point"],

        grouped["simulated_on_hand_inventory"]
        <= grouped["target_stock_level"]
    ],
    [
        "REORDER NOW",
        "MONITOR"
    ],
    default="HEALTHY"
)

grouped["reorder_priority"] = np.select(
    [
        grouped["inventory_status"] == "REORDER NOW",
        grouped["inventory_status"] == "MONITOR"
    ],
    [
        "HIGH",
        "MEDIUM"
    ],
    default="LOW"
)

# ============================================================
# ABC PRODUCT-STORE CLASSIFICATION
# ============================================================

print("\n========== ABC CLASSIFICATION ==========")

grouped = grouped.sort_values(
    "forecast_revenue",
    ascending=False
).reset_index(drop=True)

total_revenue = grouped["forecast_revenue"].sum()

if total_revenue > 0:
    grouped["cumulative_revenue_share"] = (
        grouped["forecast_revenue"].cumsum() /
        total_revenue
    )
else:
    grouped["cumulative_revenue_share"] = 0.0

grouped["abc_category"] = np.select(
    [
        grouped["cumulative_revenue_share"] <= 0.80,
        grouped["cumulative_revenue_share"] <= 0.95
    ],
    [
        "A",
        "B"
    ],
    default="C"
)

# ============================================================
# FINAL OUTPUT
# ============================================================

final_columns = [
    "item_id",
    "store_id",
    "forecast_28_day_demand",
    "average_daily_demand",
    "daily_demand_std",
    "lead_time_demand",
    "safety_stock",
    "reorder_point",
    "target_stock_level",
    "simulated_on_hand_inventory",
    "simulated_stock_cover_days",
    "suggested_reorder_quantity",
    "inventory_status",
    "reorder_priority",
    "forecast_revenue",
    "average_sell_price",
    "cumulative_revenue_share",
    "abc_category",
    "forecast_days"
]

recommendations = grouped[final_columns].copy()

recommendations.to_parquet(
    OUTPUT_FILE,
    index=False,
    compression="zstd"
)

print(f"\nRecommendations saved: {OUTPUT_FILE}")

# ============================================================
# INVENTORY SUMMARY
# ============================================================

print("\n========== INVENTORY RECOMMENDATION SUMMARY ==========")

status_summary = recommendations[
    "inventory_status"
].value_counts()

priority_summary = recommendations[
    "reorder_priority"
].value_counts()

abc_summary = recommendations[
    "abc_category"
].value_counts()

total_pairs = len(recommendations)

reorder_count = int(
    (recommendations["inventory_status"] == "REORDER NOW").sum()
)

monitor_count = int(
    (recommendations["inventory_status"] == "MONITOR").sum()
)

healthy_count = int(
    (recommendations["inventory_status"] == "HEALTHY").sum()
)

total_reorder_quantity = int(
    recommendations["suggested_reorder_quantity"].sum()
)

print(f"Total product-store pairs : {total_pairs:,}")
print(f"Reorder now               : {reorder_count:,}")
print(f"Monitor                   : {monitor_count:,}")
print(f"Healthy                   : {healthy_count:,}")
print(f"Total suggested units     : {total_reorder_quantity:,}")

print("\nABC classification:")

for category in ["A", "B", "C"]:
    print(
        f"Category {category}: "
        f"{int(abc_summary.get(category, 0)):,}"
    )

print("\nInventory status:")

for status in ["REORDER NOW", "MONITOR", "HEALTHY"]:
    print(
        f"{status}: "
        f"{int(status_summary.get(status, 0)):,}"
    )

# ============================================================
# VALIDATION
# ============================================================

print("\n========== VALIDATION CHECKS ==========")

checks = {
    "All product-store pairs generated":
        len(recommendations) == 30490,

    "No duplicate product-store records":
        not recommendations.duplicated(
            ["item_id", "store_id"]
        ).any(),

    "No missing reorder quantities":
        recommendations["suggested_reorder_quantity"].isna().sum() == 0,

    "No negative reorder quantities":
        (recommendations["suggested_reorder_quantity"] < 0).sum() == 0,

    "No negative simulated inventory":
        (recommendations["simulated_on_hand_inventory"] < 0).sum() == 0,

    "All ABC categories valid":
        recommendations["abc_category"].isin(["A", "B", "C"]).all(),

    "All inventory statuses valid":
        recommendations["inventory_status"].isin(
            ["REORDER NOW", "MONITOR", "HEALTHY"]
        ).all(),

    "Output file exists":
        OUTPUT_FILE.exists()
}

for name, passed in checks.items():
    print(f"{name:<45}: {'PASS' if passed else 'FAIL'}")

all_passed = all(checks.values())

# ============================================================
# SAVE REPORT
# ============================================================

report = f"""
===========================================================================
STOCKPILOT AI - INVENTORY RECOMMENDATION REPORT
===========================================================================

MODEL
LightGBM Demand Forecast + Inventory Intelligence

IMPORTANT DATA LIMITATION
Actual inventory and supplier lead-time information are not
available in the M5 dataset. Inventory quantities and lead
time are simulated demonstration assumptions.

ASSUMPTIONS
Supplier lead time       : {LEAD_TIME_DAYS} days
Review period            : {REVIEW_PERIOD_DAYS} days
Service level            : 95%
Simulated stock coverage : {MIN_STOCK_COVER_DAYS}-{MAX_STOCK_COVER_DAYS} days
Random seed              : {RANDOM_SEED}

PRODUCT-STORE SUMMARY
Total pairs              : {total_pairs:,}
Reorder now              : {reorder_count:,}
Monitor                  : {monitor_count:,}
Healthy                  : {healthy_count:,}

REORDER SUMMARY
Total suggested reorder quantity: {total_reorder_quantity:,}

ABC CLASSIFICATION
Category A: {int(abc_summary.get("A", 0)):,}
Category B: {int(abc_summary.get("B", 0)):,}
Category C: {int(abc_summary.get("C", 0)):,}

ABC categories are based on cumulative forecast revenue:
A = first 80%, B = next 15%, C = remaining 5%.

VALIDATION CHECKS
"""

for name, passed in checks.items():
    report += f"\n{name}: {'PASS' if passed else 'FAIL'}"

report += (
    "\n\nOVERALL STATUS: "
    + ("ALL CHECKS PASSED" if all_passed else "VALIDATION FAILED")
)

report += f"""

OUTPUT FILE
{OUTPUT_FILE}
"""

REPORT_FILE.write_text(report, encoding="utf-8")

print("\n========== OUTPUT FILES ==========")
print(f"Recommendations: {OUTPUT_FILE}")
print(f"Report         : {REPORT_FILE}")

print("\n" + "=" * 75)

if all_passed:
    print("INVENTORY INTELLIGENCE ENGINE COMPLETED SUCCESSFULLY")
else:
    print("INVENTORY VALIDATION FAILED")

print("=" * 75)

if not all_passed:
    raise RuntimeError("One or more inventory validation checks failed.")
