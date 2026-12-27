
from pathlib import Path
import duckdb

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT_PATH = Path("D:/StockPilot-AI")

SALES_PATH = (
    PROJECT_PATH
    / "data/processed/daily_sales/year=2011/chunk_0001.parquet"
)

CALENDAR_PATH = (
    PROJECT_PATH
    / "data/processed/sales_day_calendar.csv"
)

PRICE_PATH = (
    PROJECT_PATH
    / "data/processed/weekly_price_master.csv"
)

# ==========================================
# CHECK INPUT FILES
# ==========================================

for path in [SALES_PATH, CALENDAR_PATH, PRICE_PATH]:
    if not path.exists():
        raise FileNotFoundError(f"File not found: {path}")

print("All input files found!")

# ==========================================
# CREATE DUCKDB CONNECTION
# ==========================================

con = duckdb.connect()

# Limit memory usage for your laptop
con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")

# ==========================================
# INTEGRATE SMALL SAMPLE
# ==========================================

print("\nRunning DuckDB integration test...")

query = f"""
SELECT
    s.item_id,
    s.store_id,
    s.d,
    c.date,
    c.wm_yr_wk,
    s.units_sold,
    p.sell_price

FROM (
    SELECT *
    FROM read_parquet('{SALES_PATH.as_posix()}')
    WHERE d = 'd_1'
    LIMIT 100
) AS s

LEFT JOIN read_csv_auto('{CALENDAR_PATH.as_posix()}') AS c
    ON s.d = c.d

LEFT JOIN read_csv_auto('{PRICE_PATH.as_posix()}') AS p
    ON s.item_id = p.item_id
    AND s.store_id = p.store_id
    AND c.wm_yr_wk = p.wm_yr_wk
"""

result = con.execute(query).fetchdf()

# ==========================================
# VALIDATION
# ==========================================

print("\n========== DUCKDB VALIDATION ==========")

print("Integrated Rows:", len(result))

print(
    "Missing Prices:",
    result["sell_price"].isna().sum()
)

print(
    "Duplicate Records:",
    result.duplicated(
        subset=["item_id", "store_id", "d"]
    ).sum()
)

print("\nSample Integrated Records:")
print(result.head(10))

print("\nDuckDB integration test completed successfully!")

con.close()
