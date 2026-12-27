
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

for year in range(2011, 2017):
    if not (DATA_DIR / f"sales_price_{year}.parquet").exists():
        raise FileNotFoundError(f"Missing data for {year}")

# ==========================================
# DUCKDB CONFIGURATION
# ==========================================

con = duckdb.connect(str(DATABASE))

con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")

# ==========================================
# REGISTER DATA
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

print("\n========== MONTHLY SALES ANALYSIS ==========")

# ==========================================
# 1. MONTHLY SALES SUMMARY
# ==========================================

monthly = con.execute("""
    SELECT
        EXTRACT(MONTH FROM date)::INTEGER AS month_number,
        STRFTIME(date, '%B') AS month_name,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT date) AS selling_days,
        ROUND(
            SUM(units_sold) * 1.0
            / COUNT(DISTINCT date),
            2
        ) AS average_daily_units
    FROM integrated_sales
    GROUP BY
        EXTRACT(MONTH FROM date),
        STRFTIME(date, '%B')
    ORDER BY month_number
""").fetchall()

print("\n--- Monthly Sales Summary ---")

print(
    f"{'Month':<15}"
    f"{'Total Units':>18}"
    f"{'Selling Days':>16}"
    f"{'Avg Daily Units':>20}"
)

for row in monthly:
    print(
        f"{row[1]:<15}"
        f"{row[2]:>18,}"
        f"{row[3]:>16,}"
        f"{row[4]:>20,.2f}"
    )

# ==========================================
# 2. HIGHEST AND LOWEST MONTHS
# ==========================================

highest = max(monthly, key=lambda row: row[4])
lowest = min(monthly, key=lambda row: row[4])

print("\n--- Monthly Performance ---")
print("Highest Average Daily Sales:", highest[1])
print("Average Daily Units:", highest[4])

print("Lowest Average Daily Sales:", lowest[1])
print("Average Daily Units:", lowest[4])

# ==========================================
# 3. YEAR-MONTH SALES TREND
# ==========================================

year_month = con.execute("""
    SELECT
        EXTRACT(YEAR FROM date)::INTEGER AS sales_year,
        EXTRACT(MONTH FROM date)::INTEGER AS month_number,
        STRFTIME(date, '%b') AS month_name,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT date) AS selling_days,
        ROUND(
            SUM(units_sold) * 1.0
            / COUNT(DISTINCT date),
            2
        ) AS average_daily_units
    FROM integrated_sales
    GROUP BY
        EXTRACT(YEAR FROM date),
        EXTRACT(MONTH FROM date),
        STRFTIME(date, '%b')
    ORDER BY sales_year, month_number
""").fetchall()

print("\n--- Year-Month Sales Trend ---")

print(
    f"{'Year':<8}"
    f"{'Month':<12}"
    f"{'Total Units':>18}"
    f"{'Selling Days':>16}"
    f"{'Avg Daily Units':>20}"
)

for row in year_month:
    print(
        f"{row[0]:<8}"
        f"{row[2]:<12}"
        f"{row[3]:>18,}"
        f"{row[4]:>16,}"
        f"{row[5]:>20,.2f}"
    )

# ==========================================
# 4. SAVE REPORT
# ==========================================

REPORT_DIR.mkdir(parents=True, exist_ok=True)

report_path = REPORT_DIR / "monthly_sales_analysis.txt"

with report_path.open("w", encoding="utf-8") as file:

    file.write("STOCKPILOT AI - MONTHLY SALES ANALYSIS\n")
    file.write("=" * 55 + "\n\n")

    file.write("MONTHLY SALES SUMMARY\n")

    for row in monthly:
        file.write(
            f"{row[1]} | Total Units: {row[2]} | "
            f"Selling Days: {row[3]} | "
            f"Average Daily Units: {row[4]}\n"
        )

    file.write("\nMONTHLY PERFORMANCE\n")
    file.write(f"Highest: {highest}\n")
    file.write(f"Lowest: {lowest}\n")

    file.write("\nYEAR-MONTH SALES TREND\n")

    for row in year_month:
        file.write(f"{row}\n")

con.close()

print("\nReport saved:", report_path)
print("\nMonthly sales analysis completed successfully!")
