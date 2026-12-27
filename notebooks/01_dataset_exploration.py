import pandas as pd
from pathlib import Path

# Project dataset location
DATA_PATH = Path("D:/StockPilot-AI/data/raw")

# Load calendar dataset
calendar = pd.read_csv(DATA_PATH / "calendar.csv")

# Display basic information
print("\n========== CALENDAR DATASET ==========")

print("\nFirst 5 Records:")
print(calendar.head())

print("\nDataset Shape:")
print(calendar.shape)

print("\nColumn Names:")
print(calendar.columns.tolist())

print("\nData Types:")
print(calendar.dtypes)

print("\nMissing Values:")
print(calendar.isnull().sum())

print("\n========== DATA QUALITY CHECK ==========")

# Convert date column to datetime
calendar["date"] = pd.to_datetime(calendar["date"])

# Date range
print("\nDate Range:")
print("Start Date:", calendar["date"].min())
print("End Date:", calendar["date"].max())

# Duplicate records
print("\nDuplicate Rows:")
print(calendar.duplicated().sum())

# Unique weekdays
print("\nUnique Weekdays:")
print(calendar["weekday"].unique())

# Unique event names
print("\nUnique Event Names:")
print(calendar["event_name_1"].dropna().unique())

# Missing value percentage
print("\nMissing Value Percentage:")
print((calendar.isnull().mean() * 100).round(2))

# Create a working copy
calendar_clean = calendar.copy()

# Convert date column
calendar_clean["date"] = pd.to_datetime(calendar_clean["date"])

# Fill missing event information
event_columns = [
    "event_name_1",
    "event_type_1",
    "event_name_2",
    "event_type_2"
]

calendar_clean[event_columns] = calendar_clean[event_columns].fillna("No Event")

# Save processed dataset
OUTPUT_PATH = Path("D:/StockPilot-AI/data/processed")

OUTPUT_PATH.mkdir(parents=True, exist_ok=True)

calendar_clean.to_csv(
    OUTPUT_PATH / "calendar_clean.csv",
    index=False
)

print("\nCleaned calendar dataset saved successfully!")
print("Final Shape:", calendar_clean.shape)
print("Remaining Missing Values:", calendar_clean.isnull().sum().sum())

# ==========================================
# SALES DATASET EXPLORATION
# ==========================================

SALES_PATH = (
    DATA_PATH
    / "sales_train_validation.csv"
    / "sales_train_validation.csv"
)

sales = pd.read_csv(SALES_PATH)

print("\n========== SALES DATASET ==========")

print("\nFirst 5 Records:")
print(sales.head())

print("\nDataset Shape:")
print(sales.shape)

print("\nColumn Names:")
print(sales.columns.tolist())

print("\nData Types:")
print(sales.dtypes)

print("\nMissing Values:")
print(sales.isnull().sum().sum())

print("\nDuplicate Rows:")
print(sales.duplicated().sum())

print("\nUnique Products:")
print(sales["item_id"].nunique())

print("\nUnique Stores:")
print(sales["store_id"].nunique())

print("\nUnique Categories:")
print(sales["cat_id"].nunique())

# ==========================================
# SALES DISTRIBUTION ANALYSIS
# ==========================================

print("\n========== STORE DISTRIBUTION ==========")

print(sales["store_id"].value_counts().sort_index())

print("\n========== CATEGORY DISTRIBUTION ==========")

print(sales["cat_id"].value_counts())

print("\n========== STATE DISTRIBUTION ==========")

print(sales["state_id"].value_counts())

print("\n========== DEPARTMENT DISTRIBUTION ==========")

print(sales["dept_id"].value_counts())

print("\n========== SALES SUMMARY ==========")

daily_columns = [
    col for col in sales.columns
    if col.startswith("d_")
]

print("Total Daily Columns:", len(daily_columns))

print("Total Units Sold Across Dataset:",
      sales[daily_columns].sum().sum())

print("Average Daily Sales Per Product-Store:",
      sales[daily_columns].mean().mean())

# ==========================================
# SELL PRICES DATASET EXPLORATION
# ==========================================

PRICE_PATH = (
    DATA_PATH
    / "sell_prices.csv"
    / "sell_prices.csv"
)

prices = pd.read_csv(PRICE_PATH)

print("\n========== SELL PRICES DATASET ==========")

print("\nFirst 5 Records:")
print(prices.head())

print("\nDataset Shape:")
print(prices.shape)

print("\nColumn Names:")
print(prices.columns.tolist())

print("\nData Types:")
print(prices.dtypes)

print("\nMissing Values:")
print(prices.isnull().sum())

print("\nDuplicate Rows:")
print(prices.duplicated().sum())

print("\nUnique Stores:")
print(prices["store_id"].nunique())

print("\nUnique Products:")
print(prices["item_id"].nunique())

print("\nSelling Price Summary:")
print(prices["sell_price"].describe())

# ==========================================
# PRICE DATA KEY VALIDATION
# ==========================================

print("\n========== PRICE KEY VALIDATION ==========")

duplicate_price_keys = prices.duplicated(
    subset=["store_id", "item_id", "wm_yr_wk"]
).sum()

print("Duplicate Store-Product-Week Keys:",
      duplicate_price_keys)

print("Unique Weeks:",
      prices["wm_yr_wk"].nunique())

print("Unique Store-Product Combinations:",
      prices[["store_id", "item_id"]]
      .drop_duplicates()
      .shape[0])

print("Price Dataset Memory Usage (MB):",
      round(
          prices.memory_usage(deep=True).sum() / (1024 ** 2),
          2
      ))

# ==========================================
# CALENDAR AND SALES DATE MAPPING VALIDATION
# ==========================================

print("\n========== DATE MAPPING VALIDATION ==========")

print("First Sales Day:")
print(calendar[calendar["d"] == "d_1"][["d", "date", "wm_yr_wk"]])

print("\nLast Sales Day:")
print(calendar[calendar["d"] == "d_1913"][["d", "date", "wm_yr_wk"]])

print("\nTotal Calendar Days:", len(calendar["d"].unique()))

print("Sales Daily Columns:", len([
    col for col in sales.columns if col.startswith("d_")
]))

print("First 3 Sales Day Labels:", [
    col for col in sales.columns if col.startswith("d_")
][:3])

print("Last 3 Sales Day Labels:", [
    col for col in sales.columns if col.startswith("d_")
][-3:])