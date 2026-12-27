
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# PRODUCT SALES TRENDS AND GROWTH ANALYSIS
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "processed" / "sales_price_integrated"
REPORT_DIR = BASE_DIR / "reports"
TEMP_DIR = BASE_DIR / "temp" / "duckdb"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

YEAR_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2011, 2017)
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
con.execute(
    f"SET temp_directory = '{TEMP_DIR.as_posix()}'"
)

con.execute(f"""
    CREATE OR REPLACE VIEW integrated_sales AS
    SELECT *
    FROM read_parquet([{parquet_paths}], union_by_name = true)
""")

report = []

MIN_BASELINE_UNITS = 100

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
print("STOCKPILOT AI - PRODUCT SALES TRENDS AND GROWTH ANALYSIS")
print("=" * 110)

# ------------------------------------------------------------
# 1. OVERALL DATA VALIDATION
# ------------------------------------------------------------

add_section("OVERALL DATA SUMMARY")

overall = con.execute("""
    SELECT
        COUNT(*) AS total_records,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT item_id) AS products,
        COUNT(DISTINCT store_id) AS stores,
        COUNT(DISTINCT date) AS selling_days
    FROM integrated_sales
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
# 2. PRODUCT-LEVEL YEARLY SALES
# ------------------------------------------------------------

add_section("PRODUCT-LEVEL YEARLY SALES")

product_yearly = con.execute("""
    SELECT
        item_id,
        cat_id,
        dept_id,
        year,
        SUM(units_sold) AS yearly_units
    FROM integrated_sales
    WHERE year BETWEEN 2012 AND 2015
    GROUP BY item_id, cat_id, dept_id, year
    ORDER BY item_id, year
""").fetchall()

line = f"Product-year records calculated: {len(product_yearly):,}"
print("\n" + line)
report.append(line)

# ------------------------------------------------------------
# 3. PRODUCT-LEVEL YEAR-OVER-YEAR GROWTH
# ------------------------------------------------------------

add_section("PRODUCT-LEVEL YEAR-OVER-YEAR GROWTH")

growth = con.execute("""
    WITH yearly AS (
        SELECT
            item_id,
            cat_id,
            dept_id,
            year,
            SUM(units_sold) AS yearly_units
        FROM integrated_sales
        WHERE year BETWEEN 2012 AND 2015
        GROUP BY item_id, cat_id, dept_id, year
    ),
    pivoted AS (
        SELECT
            item_id,
            cat_id,
            dept_id,
            MAX(CASE WHEN year = 2012 THEN yearly_units END) AS sales_2012,
            MAX(CASE WHEN year = 2013 THEN yearly_units END) AS sales_2013,
            MAX(CASE WHEN year = 2014 THEN yearly_units END) AS sales_2014,
            MAX(CASE WHEN year = 2015 THEN yearly_units END) AS sales_2015
        FROM yearly
        GROUP BY item_id, cat_id, dept_id
    )
    SELECT
        item_id,
        cat_id,
        dept_id,
        sales_2012,
        sales_2013,
        sales_2014,
        sales_2015,
        ROUND(
            100.0 * (sales_2013 - sales_2012)
            / NULLIF(sales_2012, 0), 2
        ) AS growth_2013,
        ROUND(
            100.0 * (sales_2014 - sales_2013)
            / NULLIF(sales_2013, 0), 2
        ) AS growth_2014,
        ROUND(
            100.0 * (sales_2015 - sales_2014)
            / NULLIF(sales_2014, 0), 2
        ) AS growth_2015,
        ROUND(
            100.0 * (sales_2015 - sales_2012)
            / NULLIF(sales_2012, 0), 2
        ) AS overall_growth
    FROM pivoted
    WHERE sales_2012 IS NOT NULL
      AND sales_2013 IS NOT NULL
      AND sales_2014 IS NOT NULL
      AND sales_2015 IS NOT NULL
""").fetchall()

eligible_products = [
    row for row in growth
    if row[3] >= MIN_BASELINE_UNITS
]

insufficient_products = [
    row for row in growth
    if row[3] < MIN_BASELINE_UNITS
]

print(f"\nProducts with complete 2012-2015 data: {len(growth):,}")
print(f"Products eligible for growth ranking: {len(eligible_products):,}")
print(f"Products below minimum baseline: {len(insufficient_products):,}")
print(f"Minimum 2012 baseline: {MIN_BASELINE_UNITS} units")

# Top products by overall growth
top_product_growth = sorted(
    eligible_products,
    key=lambda x: x[10],
    reverse=True
)[:10]

top_product_rows = [
    (
        row[0],
        row[1],
        row[2],
        row[3],
        row[6],
        row[7] if row[7] is not None else "N/A",
        row[8] if row[8] is not None else "N/A",
        row[9] if row[9] is not None else "N/A",
        row[10]
    )
    for row in top_product_growth
]

columns = [
    "Product", "Category", "Department",
    "2012 Units", "2015 Units",
    "2013 Growth %", "2014 Growth %",
    "2015 Growth %", "Overall Growth %"
]

display_rows(
    "TOP 10 PRODUCTS BY 2012-2015 GROWTH",
    columns,
    top_product_rows
)
add_rows("TOP 10 PRODUCTS BY 2012-2015 GROWTH", columns, top_product_rows)

# ------------------------------------------------------------
# 4. PRODUCTS WITH ZERO OR LOW BASELINE
# ------------------------------------------------------------

add_section("PRODUCTS WITH ZERO OR LOW BASELINE SALES")

baseline_summary = [
    ("Zero 2012 sales", sum(1 for row in growth if row[3] == 0)),
    ("Below 100 units in 2012", len(insufficient_products)),
    ("Eligible for percentage-growth ranking", len(eligible_products))
]

for label, count in baseline_summary:
    line = f"{label:<45}: {count:,}"
    print(line)
    report.append(line)

# ------------------------------------------------------------
# 5. PRODUCT-LEVEL TREND CLASSIFICATION
# ------------------------------------------------------------

add_section("PRODUCT-LEVEL TREND CLASSIFICATION")

trend_rows = con.execute("""
    WITH yearly AS (
        SELECT
            item_id,
            cat_id,
            dept_id,
            year,
            SUM(units_sold) AS yearly_units
        FROM integrated_sales
        WHERE year BETWEEN 2012 AND 2015
        GROUP BY item_id, cat_id, dept_id, year
    ),
    pivoted AS (
        SELECT
            item_id,
            cat_id,
            dept_id,
            MAX(CASE WHEN year = 2012 THEN yearly_units END) AS sales_2012,
            MAX(CASE WHEN year = 2013 THEN yearly_units END) AS sales_2013,
            MAX(CASE WHEN year = 2014 THEN yearly_units END) AS sales_2014,
            MAX(CASE WHEN year = 2015 THEN yearly_units END) AS sales_2015
        FROM yearly
        GROUP BY item_id, cat_id, dept_id
    ),
    classified AS (
        SELECT
            *,
            CASE
                WHEN sales_2015 > sales_2012 * 1.10
                    THEN 'Growing'
                WHEN sales_2015 < sales_2012 * 0.90
                    THEN 'Declining'
                ELSE 'Stable'
            END AS trend
        FROM pivoted
        WHERE sales_2012 IS NOT NULL
          AND sales_2013 IS NOT NULL
          AND sales_2014 IS NOT NULL
          AND sales_2015 IS NOT NULL
    )
    SELECT
        trend,
        COUNT(*) AS products,
        SUM(sales_2012) AS units_2012,
        SUM(sales_2015) AS units_2015
    FROM classified
    GROUP BY trend
    ORDER BY products DESC
""").fetchall()

trend_columns = [
    "Trend", "Products", "2012 Units", "2015 Units"
]

display_rows(
    "PRODUCT-LEVEL TREND SUMMARY",
    trend_columns,
    trend_rows
)
add_rows("PRODUCT-LEVEL TREND SUMMARY", trend_columns, trend_rows)

# ------------------------------------------------------------
# 6. PRODUCT-STORE GROWTH ANALYSIS
# ------------------------------------------------------------

add_section("PRODUCT-STORE GROWTH ANALYSIS")

product_store_growth = con.execute("""
    WITH yearly AS (
        SELECT
            item_id,
            store_id,
            year,
            SUM(units_sold) AS yearly_units
        FROM integrated_sales
        WHERE year IN (2012, 2015)
        GROUP BY item_id, store_id, year
    ),
    pivoted AS (
        SELECT
            item_id,
            store_id,
            MAX(CASE WHEN year = 2012 THEN yearly_units END) AS sales_2012,
            MAX(CASE WHEN year = 2015 THEN yearly_units END) AS sales_2015
        FROM yearly
        GROUP BY item_id, store_id
    )
    SELECT
        item_id,
        store_id,
        sales_2012,
        sales_2015,
        ROUND(
            100.0 * (sales_2015 - sales_2012)
            / NULLIF(sales_2012, 0), 2
        ) AS growth_pct
    FROM pivoted
    WHERE sales_2012 IS NOT NULL
      AND sales_2015 IS NOT NULL
""").fetchall()

eligible_store_growth = [
    row for row in product_store_growth
    if row[2] >= MIN_BASELINE_UNITS
]

print(f"\nTotal product-store combinations: {len(product_store_growth):,}")
print(f"Eligible combinations for growth ranking: {len(eligible_store_growth):,}")
print(f"Minimum 2012 baseline: {MIN_BASELINE_UNITS} units")

# ------------------------------------------------------------
# 7. TOP GROWING PRODUCT-STORE COMBINATIONS
# ------------------------------------------------------------

add_section("TOP GROWING PRODUCT-STORE COMBINATIONS")

top_growing = sorted(
    eligible_store_growth,
    key=lambda x: x[4],
    reverse=True
)[:10]

growing_columns = [
    "Product", "Store", "2012 Units", "2015 Units", "Growth %"
]

display_rows(
    "TOP 10 GROWING PRODUCT-STORE COMBINATIONS",
    growing_columns,
    top_growing
)
add_rows(
    "TOP 10 GROWING PRODUCT-STORE COMBINATIONS",
    growing_columns,
    top_growing
)

# ------------------------------------------------------------
# 8. TOP DECLINING PRODUCT-STORE COMBINATIONS
# ------------------------------------------------------------

add_section("TOP DECLINING PRODUCT-STORE COMBINATIONS")

top_declining = sorted(
    eligible_store_growth,
    key=lambda x: x[4]
)[:10]

display_rows(
    "TOP 10 DECLINING PRODUCT-STORE COMBINATIONS",
    growing_columns,
    top_declining
)
add_rows(
    "TOP 10 DECLINING PRODUCT-STORE COMBINATIONS",
    growing_columns,
    top_declining
)

# ------------------------------------------------------------
# 9. METHODOLOGY AND BUSINESS NOTES
# ------------------------------------------------------------

add_section("METHODOLOGY AND BUSINESS NOTES")

notes = [
    "The analysis compares complete calendar years 2012, 2013, 2014 and 2015.",
    "2011 and 2016 are excluded because they are partial years.",
    "Product-level sales aggregate units across all stores.",
    "Product-store-level sales are analyzed separately.",
    "Percentage-growth rankings require at least 100 units in the 2012 baseline.",
    "A zero baseline makes percentage growth undefined.",
    "N/A indicates that a previous year's baseline was zero.",
    "Growing means 2015 sales are more than 10% above 2012 sales.",
    "Declining means 2015 sales are more than 10% below 2012 sales.",
    "Stable means the difference is within the 10% threshold.",
    "Trend classification is based on endpoint comparison, not every year's direction.",
    "Growth does not necessarily prove increased demand or business success.",
    "Observed sales can be affected by availability, pricing, and other factors."
]

for note in notes:
    print("- " + note)
    report.append("- " + note)

# ------------------------------------------------------------
# 10. SAVE REPORT
# ------------------------------------------------------------

report_path = REPORT_DIR / "product_sales_trends_analysis.txt"

report.append("")
report.append("=" * 110)
report.append("PRODUCT SALES TRENDS ANALYSIS COMPLETED")
report.append("=" * 110)

report_path.write_text("\n".join(report), encoding="utf-8")

con.close()

print("\n" + "=" * 110)
print("PRODUCT SALES TRENDS ANALYSIS COMPLETED")
print("=" * 110)
print(f"Report saved: {report_path}")
