
from pathlib import Path
import pandas as pd

# Project paths
PROJECT_PATH = Path("D:/StockPilot-AI")

PRICE_PATH = (
    PROJECT_PATH
    / "data"
    / "raw"
    / "sell_prices.csv"
    / "sell_prices.csv"
)

OUTPUT_PATH = (
    PROJECT_PATH
    / "data"
    / "processed"
)

OUTPUT_PATH.mkdir(parents=True, exist_ok=True)

# Required columns
required_columns = [
    "store_id",
    "item_id",
    "wm_yr_wk",
    "sell_price"
]

print("Loading weekly price dataset...")

# Load only required columns
prices = pd.read_csv(
    PRICE_PATH,
    usecols=required_columns
)

print("\n========== WEEKLY PRICE MASTER ==========")

print("Total Rows:", len(prices))
print("Total Columns:", len(prices.columns))

print("\nUnique Products:", prices["item_id"].nunique())
print("Unique Stores:", prices["store_id"].nunique())
print("Unique Weeks:", prices["wm_yr_wk"].nunique())

# Validate product-store-week combinations
print(
    "\nDuplicate Product-Store-Week Keys:",
    prices.duplicated(
        subset=["store_id", "item_id", "wm_yr_wk"]
    ).sum()
)

print(
    "Missing Values:",
    prices.isnull().sum().sum()
)

print("\nPrice Statistics:")
print(prices["sell_price"].describe())

# Save processed dataset
output_file = OUTPUT_PATH / "weekly_price_master.csv"

prices.to_csv(
    output_file,
    index=False
)

print("\nWeekly price master saved successfully!")
print("Saved Location:", output_file)
