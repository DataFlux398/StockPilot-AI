
from pathlib import Path
import duckdb
import shutil

# ============================================================
# STOCKPILOT AI
# FORECASTING FEATURE ENGINEERING
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

SOURCE_DIR = BASE_DIR / "data" / "processed" / "sales_price_integrated"
OUTPUT_DIR = BASE_DIR / "data" / "processed" / "forecasting_features_v1"

TEMP_DIR = BASE_DIR / "temp" / "duckdb"
REPORT_DIR = BASE_DIR / "reports"

TEMP_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

YEAR_FILES = [
    SOURCE_DIR / f"sales_price_{year}.parquet"
    for year in range(2011, 2017)
]

MEMORY_LIMIT = "1GB"
THREADS = 2

print("=" * 75)
print("STOCKPILOT AI - FORECASTING FEATURE ENGINEERING")
print("=" * 75)

# ------------------------------------------------------------
# 1. CHECK SOURCE FILES
# ------------------------------------------------------------

for file in YEAR_FILES:
    if not file.exists():
        raise FileNotFoundError(f"Missing source file: {file}")

print("\nAll six integrated yearly files found.")

if OUTPUT_DIR.exists():
    raise FileExistsError(
        f"\nOutput folder already exists:\n{OUTPUT_DIR}\n"
        "Check the folder before running again."
    )

# ------------------------------------------------------------
# 2. CONNECT TO DUCKDB
# ------------------------------------------------------------

con = duckdb.connect()

con.execute(f"SET memory_limit = '{MEMORY_LIMIT}'")
con.execute(f"SET threads = {THREADS}")
con.execute(f"SET temp_directory = '{TEMP_DIR.as_posix()}'")

print("\nDuckDB configuration:")
print(f"Memory limit : {MEMORY_LIMIT}")
print(f"Threads      : {THREADS}")
print(f"Temp folder  : {TEMP_DIR}")

# ------------------------------------------------------------
# 3. CREATE SOURCE VIEW
# ------------------------------------------------------------

parquet_paths = ", ".join(
    "'" + str(file).replace("\\", "/").replace("'", "''") + "'"
    for file in YEAR_FILES
)

con.execute(f"""
    CREATE VIEW integrated_sales AS
    SELECT *
    FROM read_parquet(
        [{parquet_paths}],
        union_by_name = true
    )
""")

# ------------------------------------------------------------
# 4. VALIDATE SOURCE DATA
# ------------------------------------------------------------

print("\n========== SOURCE DATA VALIDATION ==========")

source_summary = con.execute("""
    SELECT
        COUNT(*) AS total_records,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT item_id) AS unique_products,
        COUNT(DISTINCT store_id) AS unique_stores,
        COUNT(DISTINCT date) AS unique_dates,
        MIN(date) AS first_date,
        MAX(date) AS last_date
    FROM integrated_sales
""").fetchone()

total_records = source_summary[0]
total_units = source_summary[1]

print(f"Total records   : {total_records:,}")
print(f"Total units     : {total_units:,}")
print(f"Unique products : {source_summary[2]:,}")
print(f"Unique stores   : {source_summary[3]:,}")
print(f"Unique dates    : {source_summary[4]:,}")
print(f"First date      : {source_summary[5]}")
print(f"Last date       : {source_summary[6]}")

if total_records != 58_327_370:
    raise ValueError("Source row count does not match validated dataset.")

if total_units != 65_695_409:
    raise ValueError("Source sales total does not match validated dataset.")

# ------------------------------------------------------------
# 5. BUILD FORECASTING FEATURES
# ------------------------------------------------------------

print("\n========== BUILDING FEATURES ==========")
print("Processing approximately 58 million rows.")

OUTPUT_DIR.mkdir(parents=True)

output_path = OUTPUT_DIR / "forecasting_features.parquet"

try:

    con.execute(f"""
        COPY (
            SELECT
                id,
                item_id,
                dept_id,
                cat_id,
                store_id,
                state_id,
                d,
                date,
                wm_yr_wk,
                year,
                units_sold,
                sell_price,

                -- Historical sales lag features

                LAG(units_sold, 1) OVER product_store_window
                    AS lag_1,

                LAG(units_sold, 7) OVER product_store_window
                    AS lag_7,

                LAG(units_sold, 14) OVER product_store_window
                    AS lag_14,

                LAG(units_sold, 28) OVER product_store_window
                    AS lag_28,

                -- Rolling 7-day average
                -- Requires exactly 7 previous observations

                CASE
                    WHEN COUNT(units_sold) OVER (
                        product_store_window
                        ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING
                    ) = 7
                    THEN AVG(units_sold) OVER (
                        product_store_window
                        ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING
                    )
                    ELSE NULL
                END AS rolling_mean_7,

                -- Rolling 28-day average
                -- Requires exactly 28 previous observations

                CASE
                    WHEN COUNT(units_sold) OVER (
                        product_store_window
                        ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING
                    ) = 28
                    THEN AVG(units_sold) OVER (
                        product_store_window
                        ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING
                    )
                    ELSE NULL
                END AS rolling_mean_28,

                -- Rolling 28-day population standard deviation

                CASE
                    WHEN COUNT(units_sold) OVER (
                        product_store_window
                        ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING
                    ) = 28
                    THEN STDDEV_POP(units_sold) OVER (
                        product_store_window
                        ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING
                    )
                    ELSE NULL
                END AS rolling_std_28,

                -- Calendar features

                DAYOFWEEK(date) AS day_of_week,
                DAY(date) AS day_of_month,
                WEEKOFYEAR(date) AS week_of_year,
                MONTH(date) AS month,
                QUARTER(date) AS quarter,

                CASE
                    WHEN DAYOFWEEK(date) IN (0, 6) THEN 1
                    ELSE 0
                END AS is_weekend

            FROM integrated_sales

            WINDOW product_store_window AS (
                PARTITION BY item_id, store_id
                ORDER BY date
            )
        )
        TO '{output_path.as_posix()}'
        (FORMAT PARQUET, COMPRESSION ZSTD)
    """)

    print("\nFeature generation completed.")

    # --------------------------------------------------------
    # 6. VALIDATE OUTPUT
    # --------------------------------------------------------

    print("\n========== OUTPUT VALIDATION ==========")

    result = con.execute(f"""
        SELECT
            COUNT(*) AS total_records,
            SUM(units_sold) AS total_units,
            COUNT(DISTINCT item_id) AS unique_products,
            COUNT(DISTINCT store_id) AS unique_stores,
            COUNT(DISTINCT date) AS unique_dates,
            MIN(date) AS first_date,
            MAX(date) AS last_date,
            COUNT(lag_1) AS lag_1_non_null,
            COUNT(lag_7) AS lag_7_non_null,
            COUNT(lag_14) AS lag_14_non_null,
            COUNT(lag_28) AS lag_28_non_null,
            COUNT(rolling_mean_7) AS rolling_7_non_null,
            COUNT(rolling_mean_28) AS rolling_28_non_null,
            COUNT(rolling_std_28) AS rolling_std_28_non_null
        FROM read_parquet('{output_path.as_posix()}')
    """).fetchone()

    # Expected non-null feature counts

    expected_lag_1 = 30_490 * (1_913 - 1)
    expected_lag_7 = 30_490 * (1_913 - 7)
    expected_lag_14 = 30_490 * (1_913 - 14)
    expected_lag_28 = 30_490 * (1_913 - 28)

    checks = [
        ("Record count preserved", result[0] == total_records),
        ("Sales total preserved", result[1] == total_units),
        ("Product count preserved", result[2] == 3049),
        ("Store count preserved", result[3] == 10),
        ("Date count preserved", result[4] == 1913),

        (
            "Date range preserved",
            result[5] == source_summary[5]
            and result[6] == source_summary[6]
        ),

        ("Lag 1 completeness", result[7] == expected_lag_1),
        ("Lag 7 completeness", result[8] == expected_lag_7),
        ("Lag 14 completeness", result[9] == expected_lag_14),
        ("Lag 28 completeness", result[10] == expected_lag_28),

        ("Rolling 7 completeness", result[11] == expected_lag_7),
        ("Rolling 28 completeness", result[12] == expected_lag_28),
        ("Rolling std completeness", result[13] == expected_lag_28),
    ]

    for name, passed in checks:
        print(f"{name:30}: {'PASS' if passed else 'FAIL'}")

    # --------------------------------------------------------
    # 7. OUTPUT SUMMARY
    # --------------------------------------------------------

    print("\n========== OUTPUT SUMMARY ==========")

    print(f"Records          : {result[0]:,}")
    print(f"Total units      : {result[1]:,}")
    print(f"Lag 1 available  : {result[7]:,}")
    print(f"Lag 7 available  : {result[8]:,}")
    print(f"Lag 14 available : {result[9]:,}")
    print(f"Lag 28 available : {result[10]:,}")
    print(f"Rolling 7        : {result[11]:,}")
    print(f"Rolling 28       : {result[12]:,}")
    print(f"Rolling Std 28   : {result[13]:,}")

    if not all(passed for _, passed in checks):
        raise ValueError("One or more output validation checks failed.")

    # --------------------------------------------------------
    # 8. SAVE VALIDATION REPORT
    # --------------------------------------------------------

    report_path = REPORT_DIR / "forecasting_features_validation.txt"

    with open(report_path, "w", encoding="utf-8") as report:

        report.write(
            "STOCKPILOT AI - FORECASTING FEATURE VALIDATION\n"
        )
        report.write("=" * 60 + "\n\n")

        report.write(f"Total records: {result[0]:,}\n")
        report.write(f"Total units: {result[1]:,}\n")
        report.write(f"Products: {result[2]:,}\n")
        report.write(f"Stores: {result[3]:,}\n")
        report.write(f"Dates: {result[4]:,}\n")
        report.write(f"First date: {result[5]}\n")
        report.write(f"Last date: {result[6]}\n\n")

        report.write(f"Lag 1 available: {result[7]:,}\n")
        report.write(f"Lag 7 available: {result[8]:,}\n")
        report.write(f"Lag 14 available: {result[9]:,}\n")
        report.write(f"Lag 28 available: {result[10]:,}\n")
        report.write(f"Rolling 7 available: {result[11]:,}\n")
        report.write(f"Rolling 28 available: {result[12]:,}\n")
        report.write(f"Rolling std available: {result[13]:,}\n\n")

        for name, passed in checks:
            report.write(
                f"{name}: {'PASS' if passed else 'FAIL'}\n"
            )

    print("\nAll validation checks passed.")
    print(f"Feature dataset : {output_path}")
    print(f"Validation file : {report_path}")

except Exception:
    if OUTPUT_DIR.exists():
        shutil.rmtree(OUTPUT_DIR)
    raise

finally:
    con.close()

print("\n" + "=" * 75)
print("FORECASTING FEATURE ENGINEERING COMPLETED SUCCESSFULLY")
print("=" * 75)
