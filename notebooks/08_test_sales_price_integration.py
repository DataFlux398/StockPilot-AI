
from pathlib import Path
import pandas as pd

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT_PATH = Path("D:/StockPilot-AI")

SALES_PATH = (
    PROJECT_PATH / "data" / "processed"
    / "daily_sales" / "year=2011" / "chunk_0001.parquet"
)

CALENDAR_PATH = (
    PROJECT_PATH / "data" / "processed"
    / "sales_day_calendar.csv"
)

PRICE_PATH = (
    PROJECT_PATH / "data" / "processed"
    / "weekly_price_master.csv"
)

# ==========================================
# LOAD SMALL SALES SAMPLE
# ==========================================

print("Loading daily sales sample...")

sales = pd.read_parquet(SALES_PATH)

# Select only the first 100 product-store combinations
sample_sales = sales[
    sales["d"] == "d_1"
].head(100).copy()

print("Sample Sales Rows:", len(sample_sales))

# ==========================================
# LOAD CALENDAR MAPPING
# ==========================================

print("\nLoading calendar mapping...")

calendar = pd.read_csv(CALENDAR_PATH)

calendar["date"] = pd.to_datetime(calendar["date"])

# Get the correct Walmart week for each date
sample_sales = sample_sales.merge(
    calendar[["d", "wm_yr_wk"]],
    on="d",
    how="left",
    validate="many_to_one"
)

# ==========================================
# LOAD WEEKLY PRICES
# ==========================================

print("\nLoading weekly prices...")

prices = pd.read_parquet(
    PRICE_PATH
) if PRICE_PATH.suffix == ".parquet" else pd.read_csv(
    PRICE_PATH,
    usecols=[
        "store_id",
        "item_id",
        "wm_yr_wk",
        "sell_price"
    ]
)

# ==========================================
# MERGE SALES WITH PRICES
# ==========================================

print("\nIntegrating sales and prices...")

integrated = sample_sales.merge(
    prices,
    on=["store_id", "item_id", "wm_yr_wk"],
    how="left",
    validate="many_to_one"
)

# ==========================================
# VALIDATION
# ==========================================

print("\n========== INTEGRATION VALIDATION ==========")

print("Sales Sample Rows:", len(sample_sales))
print("Integrated Rows:", len(integrated))

print(
    "Missing Prices:",
    integrated["sell_price"].isnull().sum()
)

print(
    "Duplicate Product-Store-Day Records:",
    integrated.duplicated(
        subset=["item_id", "store_id", "d"]
    ).sum()
)

print("\nSample Integrated Records:")
print(
    integrated[
        [
            "item_id",
            "store_id",
            "date",
            "wm_yr_wk",
            "units_sold",
            "sell_price"
        ]
    ].head(10)
)

print("\nIntegration test completed!")
