
from pathlib import Path
import pandas as pd

# Project paths
PROJECT_PATH = Path("D:/StockPilot-AI")

SALES_PATH = (
    PROJECT_PATH
    / "data"
    / "raw"
    / "sales_train_validation.csv"
    / "sales_train_validation.csv"
)

OUTPUT_PATH = (
    PROJECT_PATH
    / "data"
    / "processed"
)

OUTPUT_PATH.mkdir(parents=True, exist_ok=True)

# Required identification columns
required_columns = [
    "id",
    "item_id",
    "dept_id",
    "cat_id",
    "store_id",
    "state_id"
]

# Load only the required columns
product_store = pd.read_csv(
    SALES_PATH,
    usecols=required_columns
)

# Save the master dataset
product_store.to_csv(
    OUTPUT_PATH / "product_store_master.csv",
    index=False
)

# Validation
print("========== PRODUCT-STORE MASTER ==========")

print("Total Rows:", len(product_store))
print("Total Columns:", len(product_store.columns))

print("\nUnique Products:", product_store["item_id"].nunique())
print("Unique Stores:", product_store["store_id"].nunique())
print(
    "Unique Product-Store Combinations:",
    product_store[["item_id", "store_id"]].drop_duplicates().shape[0]
)

print(
    "Duplicate Product-Store Combinations:",
    product_store.duplicated(
        subset=["item_id", "store_id"]
    ).sum()
)

print(
    "Missing Values:",
    product_store.isnull().sum().sum()
)

print("\nFirst 5 Records:")
print(product_store.head())

print("\nProduct-Store Master saved successfully!")
