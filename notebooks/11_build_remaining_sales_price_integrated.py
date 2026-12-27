
from pathlib import Path
import duckdb

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT = Path("D:/StockPilot-AI")

SALES_DIR = PROJECT / "data/processed/daily_sales"
CALENDAR = PROJECT / "data/processed/sales_day_calendar.csv"
PRICES = PROJECT / "data/processed/weekly_price_master.csv"

OUTPUT_DIR = PROJECT / "data/processed/sales_price_integrated"
TEMP_DIR = PROJECT / "temp/duckdb"

DATABASE = PROJECT / "database/stockpilot.duckdb"

# ==========================================
# EXPECTED VALIDATION VALUES
# ==========================================

EXPECTED = {
    2012: (11_159_340, 12_061_837),
    2013: (11_128_850, 13_135_753),
    2014: (11_128_850, 13_089_776),
    2015: (11_128_850, 13_800_811),
    2016: (3_506_350, 4_750_647),
}

# ==========================================
# SAFETY CHECKS
# ==========================================

if not (OUTPUT_DIR / "_SUCCESS").exists():
    raise RuntimeError(
        "2011 integration marker is missing. "
        "Stop and verify the previous milestone."
    )

year_2011 = OUTPUT_DIR / "sales_price_2011.parquet"

if not year_2011.exists():
    raise FileNotFoundError(
        "Validated 2011 output file is missing."
    )

for path in [SALES_DIR, CALENDAR, PRICES]:
    if not path.exists():
        raise FileNotFoundError(f"Missing input: {path}")

for year in EXPECTED:
    output_file = OUTPUT_DIR / f"sales_price_{year}.parquet"

    if output_file.exists():
        raise FileExistsError(
            f"{output_file.name} already exists. "
            "Do not overwrite existing results."
        )

# ==========================================
# DIRECTORY PREPARATION
# ==========================================

TEMP_DIR.mkdir(parents=True, exist_ok=True)

# ==========================================
# DUCKDB CONFIGURATION
# ==========================================

con = duckdb.connect(str(DATABASE))

con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")

con.execute(
    f"SET temp_directory = '{TEMP_DIR.as_posix()}'"
)

# ==========================================
# REGISTER SOURCE DATASETS
# ==========================================

print("Preparing source datasets...")

sales_glob = (
    SALES_DIR.as_posix()
    + "/year=*/chunk_*.parquet"
)

con.execute(f"""
    CREATE OR REPLACE VIEW daily_sales AS
    SELECT *
    FROM read_parquet(
        '{sales_glob}',
        hive_partitioning = false
    )
""")

con.execute(f"""
    CREATE OR REPLACE VIEW calendar AS
    SELECT *
    FROM read_csv_auto('{CALENDAR.as_posix()}')
""")

con.execute(f"""
    CREATE OR REPLACE VIEW weekly_prices AS
    SELECT *
    FROM read_csv_auto('{PRICES.as_posix()}')
""")

# ==========================================
# VALIDATE EXISTING 2011 OUTPUT
# ==========================================

print("\nChecking existing 2011 output...")

rows_2011, units_2011 = con.execute("""
    SELECT COUNT(*), SUM(units_sold)
    FROM read_parquet(
        'D:/StockPilot-AI/data/processed/sales_price_integrated/sales_price_2011.parquet'
    )
""").fetchone()

if (rows_2011, units_2011) != (10_275_130, 8_856_585):
    raise RuntimeError("2011 validation failed.")

print("2011 output verified. It will not be modified.")

# ==========================================
# PROCESS 2012–2016
# ==========================================

total_rows = rows_2011
total_units = units_2011

for year, expected_values in EXPECTED.items():

    expected_rows, expected_units = expected_values

    print(f"\nProcessing year: {year}")

    output_file = OUTPUT_DIR / f"sales_price_{year}.parquet"

    query = f"""
        COPY (
            SELECT
                s.id,
                s.item_id,
                s.dept_id,
                s.cat_id,
                s.store_id,
                s.state_id,
                s.d,
                c.date,
                c.wm_yr_wk,
                s.year,
                s.units_sold,
                p.sell_price

            FROM daily_sales s

            LEFT JOIN calendar c
                ON s.d = c.d

            LEFT JOIN weekly_prices p
                ON s.item_id = p.item_id
                AND s.store_id = p.store_id
                AND c.wm_yr_wk = p.wm_yr_wk

            WHERE s.year = {year}
        )
        TO '{output_file.as_posix()}'
        (FORMAT PARQUET, COMPRESSION ZSTD)
    """

    con.execute(query)

    actual_rows, actual_units = con.execute(f"""
        SELECT COUNT(*), SUM(units_sold)
        FROM read_parquet('{output_file.as_posix()}')
    """).fetchone()

    print("Expected Rows:", expected_rows)
    print("Actual Rows:", actual_rows)

    print("Expected Units:", expected_units)
    print("Actual Units:", actual_units)

    if actual_rows != expected_rows:
        raise RuntimeError(f"{year} row validation failed.")

    if actual_units != expected_units:
        raise RuntimeError(f"{year} sales validation failed.")

    missing_prices, positive_sales_without_price = con.execute(f"""
        SELECT
            COUNT(*) FILTER (WHERE sell_price IS NULL),
            COUNT(*) FILTER (
                WHERE sell_price IS NULL
                AND units_sold > 0
            )
        FROM read_parquet('{output_file.as_posix()}')
    """).fetchone()

    print("Missing Prices:", missing_prices)
    print(
        "Positive Sales Without Price:",
        positive_sales_without_price
    )

    if positive_sales_without_price != 0:
        raise RuntimeError(
            f"{year} has positive sales without a price."
        )

    total_rows += actual_rows
    total_units += actual_units

    print(f"{year} validation passed.")

# ==========================================
# FINAL VALIDATION
# ==========================================

print("\n========== ALL-YEAR VALIDATION ==========")

print("Expected Total Rows:", 58_327_370)
print("Actual Total Rows:", total_rows)

print("Expected Total Units:", 65_695_409)
print("Actual Total Units:", total_units)

if total_rows != 58_327_370:
    raise RuntimeError("Overall row count validation failed.")

if total_units != 65_695_409:
    raise RuntimeError("Overall sales quantity validation failed.")

# ==========================================
# COMPLETION MARKER
# ==========================================

(OUTPUT_DIR / "_SUCCESS_ALL_YEARS").write_text(
    "2011–2016 sales-price integration completed and validated.\n",
    encoding="utf-8"
)

print("\nAll six years integrated and validated successfully!")

con.close()
