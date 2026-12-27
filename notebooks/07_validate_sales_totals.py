
from pathlib import Path
import pandas as pd

PROJECT_PATH = Path("D:/StockPilot-AI")

OUTPUT_PATH = (
    PROJECT_PATH / "data" / "processed" / "daily_sales"
)

EXPECTED_TOTAL_SALES = 65_695_409

total_sales = 0
total_files = 0

yearly_sales = {}

print("Checking saved sales quantities...")

for year_folder in sorted(OUTPUT_PATH.glob("year=*")):

    year = int(year_folder.name.split("=")[1])
    year_total = 0

    for file in sorted(year_folder.glob("*.parquet")):

        df = pd.read_parquet(
            file,
            columns=["units_sold"]
        )

        year_total += int(df["units_sold"].sum())
        total_files += 1

    yearly_sales[year] = year_total
    total_sales += year_total

    print(f"Year {year}: {year_total:,} units")

print("\n========== SALES TOTAL VALIDATION ==========")

print("Parquet Files Checked:", total_files)
print("Original Sales Total:", f"{EXPECTED_TOTAL_SALES:,}")
print("Processed Sales Total:", f"{total_sales:,}")
print("Difference:", f"{total_sales - EXPECTED_TOTAL_SALES:,}")

if total_sales != EXPECTED_TOTAL_SALES:
    raise ValueError("Sales quantity validation failed!")

print("\nSales quantities preserved successfully!")
