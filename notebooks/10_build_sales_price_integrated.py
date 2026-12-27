
from pathlib import Path
import duckdb

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT = Path("D:/StockPilot-AI")

SALES_DIR = PROJECT / "data/processed/daily_sales"
CALENDAR = PROJECT / "data/processed/sales_day_calendar.csv"
PRICES = PROJECT / "data/processed/weekly_price_master.csv"

OUTPUT_DIR = (
    PROJECT / "data/processed/sales_price_integrated"
)

TEMP_DIR = PROJECT / "temp/duckdb"

# ==========================================
# SAFETY CHECKS
# ==========================================

if not (SALES_DIR / "_SUCCESS").exists():
    raise RuntimeError("Daily sales transformation is not verified.")

for path in [CALENDAR, PRICES]:
    if not path.exists():
        raise FileNotFoundError(f"Missing input: {path}")

if OUTPUT_DIR.exists():
    raise FileExistsError(
        f"Output folder already exists: {OUTPUT_DIR}\n"
        "Do not overwrite existing results."
    )

OUTPUT_DIR.mkdir(parents=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

# ==========================================
# DUCKDB CONFIGURATION
# ==========================================

con = duckdb.connect(
    str(PROJECT / "database/stockpilot.duckdb")
)

con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")
con.execute(
    f"SET temp_directory = '{TEMP_DIR.as_posix()}'"
)

# ==========================================
# INPUT FILE REGISTRATION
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
# PROCESS ONE YEAR AT A TIME
# ==========================================

years = [2011]

total_rows = 0
total_units = 0

for year in years:

    print(f"\nProcessing year: {year}")

    output_file = (
        OUTPUT_DIR / f"sales_price_{year}.parquet"
    )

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

    stats = con.execute(f"""
        SELECT
            COUNT(*) AS total_rows,
            COALESCE(SUM(units_sold), 0) AS total_units
        FROM read_parquet('{output_file.as_posix()}')
    """).fetchone()

    year_rows, year_units = stats

    total_rows += year_rows
    total_units += year_units

    print("Rows:", year_rows)
    print("Units Sold:", year_units)
    print("Saved:", output_file.name)


# ==========================================
# FINAL VALIDATION
# ==========================================

EXPECTED_ROWS = 10_275_130
EXPECTED_UNITS = 8_856_585

print("\n========== FINAL VALIDATION ==========")

print("Expected Rows:", EXPECTED_ROWS)
print("Actual Rows:", total_rows)

print("Expected Units:", EXPECTED_UNITS)
print("Actual Units:", total_units)

print("Row Count Match:", total_rows == EXPECTED_ROWS)
print("Sales Quantity Match:", total_units == EXPECTED_UNITS)

if total_rows != EXPECTED_ROWS:
    raise RuntimeError("Integrated row count validation failed.")

if total_units != EXPECTED_UNITS:
    raise RuntimeError("Integrated sales quantity validation failed.")

# ==========================================
# MISSING PRICE VALIDATION
# ==========================================

print("\nChecking missing prices...")

missing_stats = con.execute("""
    SELECT
        COUNT(*) FILTER (
            WHERE sell_price IS NULL
        ) AS missing_prices,

        COUNT(*) FILTER (
            WHERE sell_price IS NULL
            AND units_sold > 0
        ) AS positive_sales_without_price

    FROM read_parquet(
        'D:/StockPilot-AI/data/processed/sales_price_integrated/sales_price_2011.parquet'
    )
""").fetchone()

print("Missing Prices:", missing_stats[0])
print("Positive Sales Without Price:", missing_stats[1])

# ==========================================
# COMPLETION MARKER
# ==========================================

(OUTPUT_DIR / "_SUCCESS").write_text(
    "2011 sales-price integration completed and validated.\n",
    encoding="utf-8"
)

print("\n2011 integration completed successfully!")

# ==========================================
# CLOSE DUCKDB CONNECTION
# ==========================================

con.close()
