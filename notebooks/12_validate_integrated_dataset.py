
from pathlib import Path
import duckdb

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT = Path("D:/StockPilot-AI")

DATA_DIR = PROJECT / "data/processed/sales_price_integrated"
DATABASE = PROJECT / "database/stockpilot.duckdb"

# ==========================================
# EXPECTED VALUES
# ==========================================

EXPECTED_ROWS = 58_327_370
EXPECTED_UNITS = 65_695_409

EXPECTED_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2011, 2017)
]

SUCCESS_MARKER = DATA_DIR / "_SUCCESS_ALL_YEARS"

# ==========================================
# SAFETY CHECKS
# ==========================================

if not SUCCESS_MARKER.exists():
    raise RuntimeError("All-years integration marker is missing.")

for file in EXPECTED_FILES:
    if not file.exists():
        raise FileNotFoundError(f"Missing file: {file}")

# ==========================================
# DUCKDB CONFIGURATION
# ==========================================

con = duckdb.connect(str(DATABASE))

con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")

# ==========================================
# VALIDATE ALL SIX FILES
# ==========================================

print("Starting consolidated dataset validation...")

all_files = [
    file.as_posix()
    for file in EXPECTED_FILES
]

file_list = ", ".join(
    "'" + file.replace("'", "''") + "'"
    for file in all_files
)

con.execute(f"""
    CREATE OR REPLACE VIEW integrated_sales AS
    SELECT *
    FROM read_parquet([{file_list}])
""")

# ==========================================
# BASIC DATASET STATISTICS
# ==========================================

stats = con.execute("""
    SELECT
        COUNT(*) AS total_rows,
        SUM(units_sold) AS total_units,
        MIN(date) AS first_date,
        MAX(date) AS last_date,
        COUNT(DISTINCT id) AS product_store_combinations,
        COUNT(DISTINCT item_id) AS unique_products,
        COUNT(DISTINCT store_id) AS unique_stores,
        COUNT(DISTINCT d) AS unique_sales_days
    FROM integrated_sales
""").fetchone()

(
    total_rows,
    total_units,
    first_date,
    last_date,
    product_store_combinations,
    unique_products,
    unique_stores,
    unique_days
) = stats

print("\n========== DATASET SUMMARY ==========")
print("Total Rows:", total_rows)
print("Total Units Sold:", total_units)
print("First Date:", first_date)
print("Last Date:", last_date)
print("Product-Store Combinations:", product_store_combinations)
print("Unique Products:", unique_products)
print("Unique Stores:", unique_stores)
print("Unique Sales Days:", unique_days)

# ==========================================
# MISSING PRICE VALIDATION
# ==========================================

missing_prices, positive_sales_without_price = con.execute("""
    SELECT
        COUNT(*) FILTER (WHERE sell_price IS NULL),
        COUNT(*) FILTER (
            WHERE sell_price IS NULL
            AND units_sold > 0
        )
    FROM integrated_sales
""").fetchone()

print("\n========== PRICE VALIDATION ==========")
print("Missing Prices:", missing_prices)
print(
    "Positive Sales Without Price:",
    positive_sales_without_price
)

# ==========================================
# DUPLICATE KEY VALIDATION
# ==========================================

print("\nChecking duplicate product-store-day records...")

duplicate_stats = con.execute("""
    SELECT COUNT(*)
    FROM (
        SELECT item_id, store_id, d
        FROM integrated_sales
        GROUP BY item_id, store_id, d
        HAVING COUNT(*) > 1
    )
""").fetchone()[0]

print("Duplicate Keys:", duplicate_stats)

# ==========================================
# FINAL VALIDATION
# ==========================================

checks = {
    "Total Rows": total_rows == EXPECTED_ROWS,
    "Total Units": total_units == EXPECTED_UNITS,
    "First Date": str(first_date) == "2011-01-29",
    "Last Date": str(last_date) == "2016-04-24",
    "Product-Store Combinations": product_store_combinations == 30490,
    "Unique Products": unique_products == 3049,
    "Unique Stores": unique_stores == 10,
    "Unique Sales Days": unique_days == 1913,
    "Positive Sales Without Price": positive_sales_without_price == 0,
    "Duplicate Keys": duplicate_stats == 0,
}

print("\n========== FINAL VALIDATION REPORT ==========")

for name, passed in checks.items():
    print(f"{name}: {'PASS' if passed else 'FAIL'}")

if not all(checks.values()):
    con.close()
    raise RuntimeError(
        "Consolidated validation failed. "
        "Review the results before proceeding."
    )

# ==========================================
# SAVE REPORT
# ==========================================

report_path = PROJECT / "reports/integrated_dataset_validation.txt"
report_path.parent.mkdir(parents=True, exist_ok=True)

with report_path.open("w", encoding="utf-8") as file:
    file.write("STOCKPILOT AI - INTEGRATED DATASET VALIDATION\n")
    file.write("=" * 50 + "\n\n")

    for name, value in zip(
        [
            "Total Rows",
            "Total Units Sold",
            "First Date",
            "Last Date",
            "Product-Store Combinations",
            "Unique Products",
            "Unique Stores",
            "Unique Sales Days",
            "Missing Prices",
            "Positive Sales Without Price",
            "Duplicate Keys",
        ],
        [
            total_rows,
            total_units,
            first_date,
            last_date,
            product_store_combinations,
            unique_products,
            unique_stores,
            unique_days,
            missing_prices,
            positive_sales_without_price,
            duplicate_stats,
        ],
    ):
        file.write(f"{name}: {value}\n")

    file.write("\nVALIDATION RESULTS\n")
    for name, passed in checks.items():
        file.write(f"{name}: {'PASS' if passed else 'FAIL'}\n")

    file.write("\nOverall Status: PASSED\n")

con.close()

print("\nValidation report saved:")
print(report_path)

print("\nConsolidated dataset validation completed successfully!")
