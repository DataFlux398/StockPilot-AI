
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# STORE AND PRODUCT PERFORMANCE COMPARISON
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "processed" / "sales_price_integrated"
REPORT_DIR = BASE_DIR / "reports"
TEMP_DIR = BASE_DIR / "temp" / "duckdb"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

YEAR_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2012, 2016)
]

for file in YEAR_FILES:
    if not file.exists():
        raise FileNotFoundError(f"Missing dataset: {file}")

parquet_paths = ", ".join(
    "'" + str(file).replace("\\", "/").replace("'", "''") + "'"
    for file in YEAR_FILES
)

con = duckdb.connect()
con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")
con.execute(f"SET temp_directory = '{TEMP_DIR.as_posix()}'")

con.execute(f"""
    CREATE OR REPLACE VIEW sales_2012_2015 AS
    SELECT *
    FROM read_parquet([{parquet_paths}], union_by_name = true)
""")

report = []

def add_section(title):
    report.append("")
    report.append("=" * 110)
    report.append(title)
    report.append("=" * 110)

def add_rows(title, columns, rows):
    report.append("")
    report.append(title)
    report.append("-" * 110)
    report.append(" | ".join(columns))
    report.append("-" * 110)

    for row in rows:
        report.append(" | ".join(str(value) for value in row))

def display_rows(title, columns, rows):
    print("\n" + title)
    print("-" * 110)
    print(" | ".join(columns))
    print("-" * 110)

    for row in rows:
        print(" | ".join(str(value) for value in row))

print("=" * 110)
print("STOCKPILOT AI - STORE AND PRODUCT PERFORMANCE COMPARISON")
print("=" * 110)

# ------------------------------------------------------------
# 1. OVERALL VALIDATION
# ------------------------------------------------------------

add_section("OVERALL DATA SUMMARY")

overall = con.execute("""
    SELECT
        COUNT(*) AS total_records,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT item_id) AS products,
        COUNT(DISTINCT store_id) AS stores,
        COUNT(DISTINCT date) AS selling_days
    FROM sales_2012_2015
""").fetchone()

summary = [
    ("Total records", f"{overall[0]:,}"),
    ("Total units sold", f"{overall[1]:,}"),
    ("Unique products", f"{overall[2]:,}"),
    ("Unique stores", f"{overall[3]:,}"),
    ("Selling dates", f"{overall[4]:,}")
]

for label, value in summary:
    line = f"{label:<30}: {value}"
    print(line)
    report.append(line)

# ------------------------------------------------------------
# 2. PRODUCT-STORE AGGREGATION
# ------------------------------------------------------------

add_section("PRODUCT-STORE SALES AGGREGATION")

con.execute("""
    CREATE OR REPLACE TEMP TABLE product_store_sales AS
    SELECT
        item_id,
        store_id,
        cat_id,
        dept_id,
        SUM(units_sold) AS total_units,
        AVG(units_sold) AS avg_daily_units,
        COUNT(*) AS observation_days
    FROM sales_2012_2015
    GROUP BY item_id, store_id, cat_id, dept_id
""")

aggregation = con.execute("""
    SELECT
        COUNT(*) AS combinations,
        COUNT(DISTINCT item_id) AS products,
        COUNT(DISTINCT store_id) AS stores,
        SUM(total_units) AS total_units,
        MIN(observation_days) AS min_days,
        MAX(observation_days) AS max_days
    FROM product_store_sales
""").fetchone()

aggregation_row = (
    aggregation[0],
    aggregation[1],
    aggregation[2],
    aggregation[3],
    aggregation[4],
    aggregation[5]
)

aggregation_columns = [
    "Combinations", "Products", "Stores",
    "Total Units", "Min Days", "Max Days"
]

display_rows(
    "PRODUCT-STORE AGGREGATION VALIDATION",
    aggregation_columns,
    [aggregation_row]
)
add_rows(
    "PRODUCT-STORE AGGREGATION VALIDATION",
    aggregation_columns,
    [aggregation_row]
)

# ------------------------------------------------------------
# 3. TOP 5 PRODUCTS IN EACH STORE
# ------------------------------------------------------------

add_section("TOP 5 PRODUCTS IN EACH STORE")

top_products = con.execute("""
    WITH ranked AS (
        SELECT
            store_id,
            item_id,
            cat_id,
            total_units,
            ROUND(avg_daily_units, 4) AS avg_daily_units,
            ROW_NUMBER() OVER (
                PARTITION BY store_id
                ORDER BY total_units DESC, item_id
            ) AS product_rank
        FROM product_store_sales
    )
    SELECT
        store_id,
        product_rank,
        item_id,
        cat_id,
        total_units,
        avg_daily_units
    FROM ranked
    WHERE product_rank <= 5
    ORDER BY store_id, product_rank
""").fetchall()

top_columns = [
    "Store", "Rank", "Product",
    "Category", "Total Units", "Avg Daily Units"
]

display_rows(
    "TOP 5 PRODUCTS IN EACH STORE",
    top_columns,
    top_products
)
add_rows(
    "TOP 5 PRODUCTS IN EACH STORE",
    top_columns,
    top_products
)

# ------------------------------------------------------------
# 4. BOTTOM 5 PRODUCTS WITH POSITIVE SALES IN EACH STORE
# ------------------------------------------------------------

add_section("BOTTOM 5 POSITIVE-SELLING PRODUCTS IN EACH STORE")

bottom_products = con.execute("""
    WITH ranked AS (
        SELECT
            store_id,
            item_id,
            cat_id,
            total_units,
            ROUND(avg_daily_units, 4) AS avg_daily_units,
            ROW_NUMBER() OVER (
                PARTITION BY store_id
                ORDER BY total_units ASC, item_id
            ) AS product_rank
        FROM product_store_sales
        WHERE total_units > 0
    )
    SELECT
        store_id,
        product_rank,
        item_id,
        cat_id,
        total_units,
        avg_daily_units
    FROM ranked
    WHERE product_rank <= 5
    ORDER BY store_id, product_rank
""").fetchall()

bottom_columns = [
    "Store", "Rank", "Product",
    "Category", "Total Units", "Avg Daily Units"
]

display_rows(
    "BOTTOM 5 POSITIVE-SELLING PRODUCTS IN EACH STORE",
    bottom_columns,
    bottom_products
)
add_rows(
    "BOTTOM 5 POSITIVE-SELLING PRODUCTS IN EACH STORE",
    bottom_columns,
    bottom_products
)

# ------------------------------------------------------------
# 5. CATEGORY-WISE STORE PERFORMANCE
# ------------------------------------------------------------

add_section("CATEGORY-WISE STORE PERFORMANCE")

category_results = con.execute("""
    WITH category_sales AS (
        SELECT
            store_id,
            cat_id,
            SUM(total_units) AS category_units
        FROM product_store_sales
        GROUP BY store_id, cat_id
    ),
    store_totals AS (
        SELECT
            store_id,
            SUM(total_units) AS store_units
        FROM product_store_sales
        GROUP BY store_id
    )
    SELECT
        c.store_id,
        c.cat_id,
        c.category_units,
        ROUND(
            100.0 * c.category_units
            / NULLIF(s.store_units, 0), 2
        ) AS sales_share_pct
    FROM category_sales c
    JOIN store_totals s
        ON c.store_id = s.store_id
    ORDER BY c.store_id, c.category_units DESC
""").fetchall()

category_columns = [
    "Store", "Category", "Category Units", "Store Sales Share %"
]

display_rows(
    "CATEGORY-WISE STORE PERFORMANCE",
    category_columns,
    category_results
)
add_rows(
    "CATEGORY-WISE STORE PERFORMANCE",
    category_columns,
    category_results
)

# ------------------------------------------------------------
# 6. TOP 10 PRODUCTS ACROSS ALL STORES
# ------------------------------------------------------------

add_section("TOP 10 PRODUCTS ACROSS ALL STORES")

product_totals = con.execute("""
    SELECT
        item_id,
        cat_id,
        SUM(total_units) AS total_units,
        COUNT(*) AS stores_with_sales,
        ROUND(AVG(avg_daily_units), 4) AS avg_daily_units_per_store
    FROM product_store_sales
    GROUP BY item_id, cat_id
    ORDER BY total_units DESC
    LIMIT 10
""").fetchall()

product_columns = [
    "Product", "Category", "Total Units",
    "Stores With Sales", "Avg Daily Units Per Store"
]

display_rows(
    "TOP 10 PRODUCTS ACROSS ALL STORES",
    product_columns,
    product_totals
)
add_rows(
    "TOP 10 PRODUCTS ACROSS ALL STORES",
    product_columns,
    product_totals
)

# ------------------------------------------------------------
# 7. PRODUCTS PERFORMING WELL ACROSS MULTIPLE STORES
# ------------------------------------------------------------

add_section("PRODUCTS RANKED IN TOP 10 OF THE MOST STORES")

consistent_products = con.execute("""
    WITH ranked AS (
        SELECT
            store_id,
            item_id,
            total_units,
            ROW_NUMBER() OVER (
                PARTITION BY store_id
                ORDER BY total_units DESC, item_id
            ) AS product_rank
        FROM product_store_sales
    ),
    top_per_store AS (
        SELECT
            item_id,
            COUNT(*) AS top_10_store_count,
            ROUND(AVG(product_rank), 2) AS average_rank
        FROM ranked
        WHERE product_rank <= 10
        GROUP BY item_id
    )
    SELECT
        item_id,
        top_10_store_count,
        average_rank
    FROM top_per_store
    ORDER BY top_10_store_count DESC, average_rank ASC, item_id
    LIMIT 20
""").fetchall()

consistent_columns = [
    "Product", "Stores In Top 10", "Average Rank"
]

display_rows(
    "PRODUCTS WITH THE WIDEST TOP-10 STORE PRESENCE",
    consistent_columns,
    consistent_products
)
add_rows(
    "PRODUCTS WITH THE WIDEST TOP-10 STORE PRESENCE",
    consistent_columns,
    consistent_products
)

# ------------------------------------------------------------
# 8. STORE PERFORMANCE COMPARISON
# ------------------------------------------------------------

add_section("STORE PERFORMANCE COMPARISON")

store_results = con.execute("""
    SELECT
        store_id,
        SUM(total_units) AS total_units,
        COUNT(DISTINCT item_id) AS products,
        ROUND(AVG(avg_daily_units), 4) AS avg_daily_units_per_product,
        ROUND(
            SUM(total_units) / 1461.0, 2
        ) AS avg_store_daily_units
    FROM product_store_sales
    GROUP BY store_id
    ORDER BY total_units DESC
""").fetchall()

store_columns = [
    "Store", "Total Units", "Products",
    "Avg Daily Units Per Product", "Avg Store Daily Units"
]

display_rows(
    "STORE PERFORMANCE COMPARISON",
    store_columns,
    store_results
)
add_rows(
    "STORE PERFORMANCE COMPARISON",
    store_columns,
    store_results
)

# ------------------------------------------------------------
# 9. METHODOLOGY AND BUSINESS NOTES
# ------------------------------------------------------------

add_section("METHODOLOGY AND BUSINESS NOTES")

notes = [
    "The analysis uses complete calendar years 2012 through 2015.",
    "2012-2015 contains 1,461 calendar days.",
    "Product-store sales are aggregated separately for every store.",
    "Top and bottom rankings are calculated within each store.",
    "Bottom rankings include only products with positive sales.",
    "A product with zero sales is excluded from the bottom-five ranking.",
    "Category sales share is calculated against the total sales of each store.",
    "Stores with the same product assortment are compared using total units and daily averages.",
    "Top-10 store presence counts the number of stores where a product ranks in that store's top 10.",
    "Average rank is calculated only across stores where the product enters the top 10.",
    "Products with strong sales in many stores may be useful candidates for broader inventory attention.",
    "Sales performance does not confirm inventory availability or stockout status.",
    "Observed sales can be influenced by demand, price, availability, and other factors."
]

for note in notes:
    print("- " + note)
    report.append("- " + note)

# ------------------------------------------------------------
# 10. SAVE REPORT
# ------------------------------------------------------------

report_path = REPORT_DIR / "store_product_comparison_analysis.txt"

report.append("")
report.append("=" * 110)
report.append("STORE AND PRODUCT PERFORMANCE COMPARISON COMPLETED")
report.append("=" * 110)

report_path.write_text("\n".join(report), encoding="utf-8")

con.close()

print("\n" + "=" * 110)
print("STORE AND PRODUCT PERFORMANCE COMPARISON COMPLETED")
print("=" * 110)
print(f"Report saved: {report_path}")
