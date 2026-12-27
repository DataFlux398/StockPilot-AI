
from pathlib import Path
import pandas as pd
import pyarrow.parquet as pq

PROJECT_PATH = Path("D:/StockPilot-AI")

OUTPUT_PATH = (
    PROJECT_PATH / "data" / "processed" / "daily_sales"
)

CALENDAR_PATH = (
    PROJECT_PATH / "data" / "processed"
    / "sales_day_calendar.csv"
)

EXPECTED_PRODUCT_STORES = 30490

# Check completion marker
if not (OUTPUT_PATH / "_SUCCESS").exists():
    raise FileNotFoundError("Completion marker is missing.")

# Load calendar to calculate expected yearly rows
calendar = pd.read_csv(CALENDAR_PATH)
calendar["date"] = pd.to_datetime(calendar["date"])

days_per_year = calendar.groupby(
    calendar["date"].dt.year
).size()

print("========== DAILY SALES VALIDATION ==========")

total_actual_rows = 0
total_expected_rows = 0

for year, number_of_days in days_per_year.items():

    year_folder = OUTPUT_PATH / f"year={year}"

    parquet_files = list(year_folder.glob("*.parquet"))

    actual_rows = sum(
        pq.ParquetFile(file).metadata.num_rows
        for file in parquet_files
    )

    expected_rows = (
        number_of_days * EXPECTED_PRODUCT_STORES
    )

    total_actual_rows += actual_rows
    total_expected_rows += expected_rows

    print(f"\nYear: {year}")
    print("Parquet Files:", len(parquet_files))
    print("Actual Rows:", f"{actual_rows:,}")
    print("Expected Rows:", f"{expected_rows:,}")
    print("Rows Match:", actual_rows == expected_rows)

# Inspect one actual Parquet file
all_files = sorted(OUTPUT_PATH.rglob("*.parquet"))

if not all_files:
    raise FileNotFoundError("No Parquet files found.")

sample_file = all_files[0]

sample_table = pq.read_table(sample_file)
sample = sample_table.to_pandas()

print("\n========== SAMPLE FILE INSPECTION ==========")
print("Sample File:", sample_file.name)
print("Columns:", sample.columns.tolist())
print("Data Types:")
print(sample.dtypes)
print("\nFirst 5 Records:")
print(sample.head())

print("\n========== FINAL RESULT ==========")
print("Actual Total Rows:", f"{total_actual_rows:,}")
print("Expected Total Rows:", f"{total_expected_rows:,}")
print("Total Rows Match:", total_actual_rows == total_expected_rows)

if total_actual_rows != total_expected_rows:
    raise ValueError("Daily sales row count validation failed.")

print("\nDaily sales dataset verified successfully!")
