
from pathlib import Path
import duckdb

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT_DIR = Path(r"D:\StockPilot-AI")
DATA_DIR = PROJECT_DIR / "data" / "processed" / "sales_price_integrated"
REPORT_DIR = PROJECT_DIR / "reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

DATABASE = PROJECT_DIR / "database" / "stockpilot.duckdb"

YEAR_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2011, 2017)
]

SUCCESS_FILE = DATA_DIR / "_SUCCESS_ALL_YEARS"

# ==========================================
# DATA VALIDATION
# ==========================================

if not SUCCESS_FILE.exists():
    raise FileNotFoundError("Integrated dataset is incomplete.")

for file in YEAR_FILES:
    if not file.exists():
        raise FileNotFoundError(f"Missing dataset: {file}")

# ==========================================
# DUCKDB CONNECTION
# ==========================================

con = duckdb.connect(str(DATABASE))

con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")

try:
    parquet_paths = ", ".join(
        "'" + str(file).replace("\\", "/").replace("'", "''") + "'"
        for file in YEAR_FILES
    )

    con.execute(f"""
        CREATE OR REPLACE VIEW integrated_sales AS
        SELECT *
        FROM read_parquet([{parquet_paths}], union_by_name = true)
    """)

    # ==========================================
    # DATASET OVERVIEW
    # ==========================================

    overview = con.execute("""
        SELECT
            SUM(units_sold),
            COUNT(DISTINCT dept_id),
            COUNT(DISTINCT item_id),
            COUNT(DISTINCT store_id)
        FROM integrated_sales
    """).fetchone()

    total_units = overview[0]
    total_departments = overview[1]
    total_products = overview[2]
    total_stores = overview[3]

    # ==========================================
    # DEPARTMENT-WISE PERFORMANCE
    # ==========================================

    department_results = con.execute("""
        SELECT
            dept_id,
            cat_id,
            COUNT(DISTINCT item_id) AS total_products,
            SUM(units_sold) AS total_units,
            COUNT(DISTINCT store_id) AS store_count,
            ROUND(
                SUM(units_sold) * 1.0 /
                COUNT(DISTINCT date), 2
            ) AS avg_daily_units,
            ROUND(
                SUM(units_sold) * 100.0 / ?,
                2
            ) AS contribution_pct
        FROM integrated_sales
        GROUP BY dept_id, cat_id
        ORDER BY total_units DESC
    """, [total_units]).fetchall()

    # ==========================================
    # CATEGORY-WISE DEPARTMENT SUMMARY
    # ==========================================

    category_results = con.execute("""
        SELECT
            cat_id,
            COUNT(DISTINCT dept_id) AS departments,
            COUNT(DISTINCT item_id) AS products,
            SUM(units_sold) AS total_units,
            ROUND(
                SUM(units_sold) * 100.0 / ?,
                2
            ) AS contribution_pct
        FROM integrated_sales
        GROUP BY cat_id
        ORDER BY total_units DESC
    """, [total_units]).fetchall()

    # ==========================================
    # TOP AND LOWEST DEPARTMENT
    # ==========================================

    top_department = department_results[0]
    lowest_department = department_results[-1]

    # ==========================================
    # REPORT GENERATION
    # ==========================================

    lines = []

    lines.append("=" * 95)
    lines.append("STOCKPILOT AI - DEPARTMENT PERFORMANCE ANALYSIS")
    lines.append("=" * 95)

    lines.append("\n--- DATASET OVERVIEW ---")
    lines.append(f"Total Units Sold : {total_units:,}")
    lines.append(f"Total Departments: {total_departments}")
    lines.append(f"Total Products   : {total_products:,}")
    lines.append(f"Total Stores     : {total_stores}")

    # Department results
    lines.append("\n--- DEPARTMENT-WISE PERFORMANCE ---")

    lines.append(
        f"{'Department':<18} {'Category':<12} "
        f"{'Products':>10} {'Units Sold':>15} "
        f"{'Stores':>8} {'Avg Daily':>12} {'Share %':>10}"
    )

    for row in department_results:
        dept, category, products, units, stores, avg_daily, share = row

        lines.append(
            f"{dept:<18} {category:<12} "
            f"{products:>10,} {units:>15,} "
            f"{stores:>8} {avg_daily:>12,.2f} {share:>10.2f}"
        )

    # Category summary
    lines.append("\n--- CATEGORY-WISE DEPARTMENT SUMMARY ---")

    lines.append(
        f"{'Category':<15} {'Departments':>12} "
        f"{'Products':>12} {'Units Sold':>18} {'Share %':>10}"
    )

    for row in category_results:
        category, departments, products, units, share = row

        lines.append(
            f"{category:<15} {departments:>12,} "
            f"{products:>12,} {units:>18,} {share:>10.2f}"
        )

    # Key findings
    lines.append("\n--- KEY FINDINGS ---")

    lines.append(f"Top Department       : {top_department[0]}")
    lines.append(f"Category              : {top_department[1]}")
    lines.append(f"Total Units Sold      : {top_department[3]:,}")
    lines.append(f"Sales Contribution    : {top_department[6]:.2f}%")

    lines.append(f"\nLowest Department     : {lowest_department[0]}")
    lines.append(f"Category              : {lowest_department[1]}")
    lines.append(f"Total Units Sold      : {lowest_department[3]:,}")
    lines.append(f"Sales Contribution    : {lowest_department[6]:.2f}%")

    lines.append("\n" + "=" * 95)
    lines.append("DEPARTMENT PERFORMANCE ANALYSIS COMPLETED")
    lines.append("=" * 95)

    report = "\n".join(lines)

    print(report)

    report_path = REPORT_DIR / "department_performance_analysis.txt"

    report_path.write_text(report, encoding="utf-8")

    print(f"\nReport saved: {report_path}")

finally:
    con.close()
