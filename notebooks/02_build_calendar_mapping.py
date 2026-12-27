
from pathlib import Path
import pandas as pd

# Project paths
PROJECT_PATH = Path("D:/StockPilot-AI")

CALENDAR_PATH = (
    PROJECT_PATH
    / "data"
    / "processed"
    / "calendar_clean.csv"
)

OUTPUT_PATH = (
    PROJECT_PATH
    / "data"
    / "processed"
)

# Load the already-cleaned calendar
calendar = pd.read_csv(CALENDAR_PATH)

# Generate sales day labels: d_1 to d_1913
sales_day_columns = [
    f"d_{i}" for i in range(1, 1914)
]

# Keep only the days present in the sales dataset
sales_calendar = calendar[
    calendar["d"].isin(sales_day_columns)
].copy()

# Sort days in their correct numerical order
sales_calendar["day_number"] = (
    sales_calendar["d"].str.replace("d_", "", regex=False).astype(int)
)

sales_calendar = sales_calendar.sort_values("day_number")

# Keep the required mapping columns
sales_calendar = sales_calendar[
    ["d", "date", "wm_yr_wk", "weekday", "month", "year"]
]

# Save the mapping
sales_calendar.to_csv(
    OUTPUT_PATH / "sales_day_calendar.csv",
    index=False
)

# Validation
print("========== SALES CALENDAR MAPPING ==========")
print("Total Mapping Rows:", len(sales_calendar))
print("Unique Sales Days:", sales_calendar["d"].nunique())
print("Missing Values:", sales_calendar.isnull().sum().sum())

print("\nFirst 5 Mappings:")
print(sales_calendar.head())

print("\nLast 5 Mappings:")
print(sales_calendar.tail())

print("\nMapping file saved successfully!")
