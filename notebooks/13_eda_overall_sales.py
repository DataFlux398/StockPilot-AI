
from pathlib import Path
import duckdb

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT = Path("D:/StockPilot-AI")

DATA_DIR = PROJECT / "data/processed/sales_price_integrated"
REPORT_DIR = PROJECT / "reports"
DATABASE = PROJECT / "database/stockpilot.duckdb"

# ==========================================
# SAFETY CHECKS
# ==========================================

if not (DATA_DIR / "_SUCCESS_ALL_YEARS").exists():
    raise RuntimeError("Integrated dataset is not validated.")

# ==========================================
# DUCKDB CONFIGURATION
# ==========================================

con = duckdb.connect(str(DATABASE))

con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")

# ==========================================
# LOAD INTEGRATED DATA
# ==========================================

files = [
    (DATA_DIR / f"sales_price_{year}.parquet").as_posix()
    for year in range(2011, 2017)
]

file_list = ", ".join(
    "'" + file.replace("'", "''") + "'"
    for file in files
)

con.execute(f"""
    CREATE OR REPLACE VIEW integrated_sales AS
    SELECT *
    FROM read_parquet([{file_list}])
""")

print("\n========== OVERALL SALES PERFORMANCE ==========")

# ==========================================
# 1. OVERALL BUSINESS METRICS
# ==========================================

overall = con.execute("""
    SELECT
        COUNT(*) AS total_records,
        SUM(units_sold) AS total_units_sold,
        AVG(units_sold) AS average_units_per_record,
        COUNT(DISTINCT item_id) AS unique_products,
        COUNT(DISTINCT store_id) AS unique_stores,
        COUNT(DISTINCT date) AS selling_days,
        SUM(units_sold) * 1.0
            / COUNT(DISTINCT date) AS average_daily_units
    FROM integrated_sales
""").fetchone()

print("\n--- Business Overview ---")
print("Total Records:", overall[0])
print("Total Units Sold:", overall[1])
print("Average Units per Product-Store-Day:", round(overall[2], 4))
print("Unique Products:", overall[3])
print("Unique Stores:", overall[4])
print("Selling Days:", overall[5])
print("Average Daily Units Sold:", round(overall[6], 2))

# ==========================================
# 2. YEARLY SALES PERFORMANCE
# ==========================================

yearly = con.execute("""
    SELECT
        year,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT date) AS selling_days,
        ROUND(
            SUM(units_sold) * 1.0
            / COUNT(DISTINCT date),
            2
        ) AS average_daily_units
    FROM integrated_sales
    GROUP BY year
    ORDER BY year
""").fetchall()

print("\n--- Yearly Sales Performance ---")
print(
    f"{'Year':<10}"
    f"{'Total Units':>18}"
    f"{'Selling Days':>16}"
    f"{'Avg Daily Units':>20}"
)

for row in yearly:
    print(
        f"{row[0]:<10}"
        f"{row[1]:>18,}"
        f"{row[2]:>16,}"
        f"{row[3]:>20,.2f}"
    )

# ==========================================
# 3. DAILY SALES EXTREMES
# ==========================================

daily = con.execute("""
    SELECT
        date,
        SUM(units_sold) AS daily_units
    FROM integrated_sales
    GROUP BY date
""")

highest = con.execute("""
    SELECT date, daily_units
    FROM (
        SELECT
            date,
            SUM(units_sold) AS daily_units
        FROM integrated_sales
        GROUP BY date
    )
    ORDER BY daily_units DESC, date
    LIMIT 1
""").fetchone()

lowest = con.execute("""
    SELECT date, daily_units
    FROM (
        SELECT
            date,
            SUM(units_sold) AS daily_units
        FROM integrated_sales
        GROUP BY date
    )
    ORDER BY daily_units ASC, date
    LIMIT 1
""").fetchone()

print("\n--- Daily Sales Extremes ---")
print("Highest Sales Day:", highest[0])
print("Units Sold:", highest[1])
print("Lowest Sales Day:", lowest[0])
print("Units Sold:", lowest[1])

# ==========================================
# 4. SAVE RESULTS
# ==========================================

REPORT_DIR.mkdir(parents=True, exist_ok=True)

report_path = REPORT_DIR / "overall_sales_performance.txt"

with report_path.open("w", encoding="utf-8") as file:
    file.write("STOCKPILOT AI - OVERALL SALES PERFORMANCE\n")
    file.write("=" * 55 + "\n\n")

    file.write("BUSINESS OVERVIEW\n")
    for label, value in zip(
        [
            "Total Records",
            "Total Units Sold",
            "Average Units per Record",
            "Unique Products",
            "Unique Stores",
            "Selling Days",
            "Average Daily Units",
        ],
        overall,
    ):
        file.write(f"{label}: {value}\n")

    file.write("\nYEARLY PERFORMANCE\n")
    for row in yearly:
        file.write(f"{row}\n")

    file.write("\nDAILY SALES EXTREMES\n")
    file.write(f"Highest Sales Day: {highest}\n")
    file.write(f"Lowest Sales Day: {lowest}\n")

con.close()

print("\nReport saved:", report_path)
print("\nOverall sales analysis completed successfully!")
