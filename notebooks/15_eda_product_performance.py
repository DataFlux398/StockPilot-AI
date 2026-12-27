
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
# VALIDATION
# ==========================================

if not SUCCESS_FILE.exists():
    raise FileNotFoundError("Integrated dataset completion marker not found.")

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
    # Safely prepare actual Parquet file paths.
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
    # OVERALL DATASET SUMMARY
    # ==========================================

    overall = con.execute("""
        SELECT
            SUM(units_sold),
            COUNT(DISTINCT item_id),
            COUNT(DISTINCT store_id)
        FROM integrated_sales
    """).fetchone()

    total_units = overall[0]
    total_products = overall[1]
    total_stores = overall[2]

    # ==========================================
    # PRODUCT-WISE AGGREGATION
    # ==========================================

    product_query = """
        SELECT
            item_id,
            cat_id,
            dept_id,
            SUM(units_sold) AS total_units,
            COUNT(DISTINCT store_id) AS store_count,
            ROUND(
                SUM(units_sold) * 100.0 / ?,
                4
            ) AS contribution_pct
        FROM integrated_sales
        GROUP BY item_id, cat_id, dept_id
    """

    top_products = con.execute(
        product_query + """
        ORDER BY total_units DESC, item_id
        LIMIT 10
        """,
        [total_units]
    ).fetchall()

    bottom_products = con.execute(
        product_query + """
        ORDER BY total_units ASC, item_id
        LIMIT 10
        """,
        [total_units]
    ).fetchall()

    # ==========================================
    # CATEGORY-WISE PERFORMANCE
    # ==========================================

    category_results = con.execute("""
        SELECT
            cat_id,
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
    # REPORT GENERATION
    # ==========================================

    lines = []

    lines.append("=" * 75)
    lines.append("STOCKPILOT AI - PRODUCT PERFORMANCE ANALYSIS")
    lines.append("=" * 75)

    lines.append("\n--- DATASET OVERVIEW ---")
    lines.append(f"Total Units Sold       : {total_units:,}")
    lines.append(f"Unique Products        : {total_products:,}")
    lines.append(f"Total Stores           : {total_stores:,}")

    # Top products
    lines.append("\n--- TOP 10 BEST-SELLING PRODUCTS ---")
    lines.append(
        f"{'Product':<15} {'Category':<12} "
        f"{'Units Sold':>15} {'Stores':>8} {'Share %':>10}"
    )

    for row in top_products:
        item, category, dept, units, stores, share = row

        lines.append(
            f"{item:<15} {category:<12} "
            f"{units:>15,} {stores:>8} {share:>10.4f}"
        )

    # Bottom products
    lines.append("\n--- BOTTOM 10 LOWEST-SELLING PRODUCTS ---")
    lines.append(
        f"{'Product':<15} {'Category':<12} "
        f"{'Units Sold':>15} {'Stores':>8} {'Share %':>10}"
    )

    for row in bottom_products:
        item, category, dept, units, stores, share = row

        lines.append(
            f"{item:<15} {category:<12} "
            f"{units:>15,} {stores:>8} {share:>10.4f}"
        )

    # Category performance
    lines.append("\n--- CATEGORY-WISE PERFORMANCE ---")
    lines.append(
        f"{'Category':<15} {'Products':>12} "
        f"{'Units Sold':>18} {'Share %':>12}"
    )

    for row in category_results:
        category, products, units, share = row

        lines.append(
            f"{category:<15} {products:>12,} "
            f"{units:>18,} {share:>12.2f}"
        )

    # Key findings
    top_product = top_products[0]
    bottom_product = bottom_products[0]

    lines.append("\n--- KEY FINDINGS ---")
    lines.append(f"Best-selling product  : {top_product[0]}")
    lines.append(f"Units sold            : {top_product[3]:,}")
    lines.append(f"Lowest-selling product: {bottom_product[0]}")
    lines.append(f"Units sold            : {bottom_product[3]:,}")

    lines.append("\n" + "=" * 75)
    lines.append("PRODUCT PERFORMANCE ANALYSIS COMPLETED")
    lines.append("=" * 75)

    report = "\n".join(lines)

    print(report)

    report_path = REPORT_DIR / "product_performance_analysis.txt"
    report_path.write_text(report, encoding="utf-8")

    print(f"\nReport saved: {report_path}")

finally:
    con.close()
