
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# SALES VOLATILITY AND DEMAND STABILITY ANALYSIS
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
con.execute(f"SET temp_directory = '{TEMP_DIR.as_posix()}'")

con.execute(f"""
    CREATE OR REPLACE VIEW integrated_sales AS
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
print("STOCKPILOT AI - SALES VOLATILITY AND DEMAND STABILITY ANALYSIS")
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
# 2. PRODUCT-STORE DAILY VOLATILITY
# ------------------------------------------------------------

add_section("PRODUCT-STORE SALES VOLATILITY")

con.execute("""
    CREATE OR REPLACE TEMP TABLE product_store_volatility AS
    SELECT
        item_id,
        store_id,
        cat_id,
        dept_id,
        COUNT(*) AS observations,
        SUM(units_sold) AS total_units,
        AVG(units_sold) AS avg_daily_sales,
        STDDEV_POP(units_sold) AS std_daily_sales,
        CASE
            WHEN AVG(units_sold) > 0
            THEN STDDEV_POP(units_sold) / AVG(units_sold)
            ELSE NULL
        END AS cv
    FROM integrated_sales
    GROUP BY item_id, store_id, cat_id, dept_id
""")

volatility_summary = con.execute("""
    SELECT
        COUNT(*) AS combinations,
        SUM(total_units) AS total_units,
        AVG(avg_daily_sales) AS avg_daily_sales,
        AVG(std_daily_sales) AS avg_std,
        AVG(cv) AS avg_cv,
        MIN(observations) AS min_observations,
        MAX(observations) AS max_observations
    FROM product_store_volatility
""").fetchone()

summary_columns = [
    "Combinations", "Total Units", "Avg Daily Sales",
    "Avg Std Dev", "Avg CV", "Min Days", "Max Days"
]

summary_row = (
    volatility_summary[0],
    volatility_summary[1],
    round(volatility_summary[2], 4),
    round(volatility_summary[3], 4),
    round(volatility_summary[4], 4),
    volatility_summary[5],
    volatility_summary[6]
)

display_rows(
    "OVERALL PRODUCT-STORE VOLATILITY SUMMARY",
    summary_columns,
    [summary_row]
)
add_rows(
    "OVERALL PRODUCT-STORE VOLATILITY SUMMARY",
    summary_columns,
    [summary_row]
)

# ------------------------------------------------------------
# 3. MOST VOLATILE PRODUCT-STORE COMBINATIONS
# ------------------------------------------------------------

add_section("TOP 10 MOST VOLATILE PRODUCT-STORE COMBINATIONS")

most_volatile = con.execute("""
    SELECT
        item_id,
        store_id,
        total_units,
        ROUND(avg_daily_sales, 4),
        ROUND(std_daily_sales, 4),
        ROUND(cv, 4)
    FROM product_store_volatility
    WHERE avg_daily_sales > 0
    ORDER BY cv DESC
    LIMIT 10
""").fetchall()

volatile_columns = [
    "Product", "Store", "Total Units",
    "Avg Daily", "Std Dev", "CV"
]

display_rows(
    "TOP 10 MOST VOLATILE COMBINATIONS",
    volatile_columns,
    most_volatile
)
add_rows(
    "TOP 10 MOST VOLATILE COMBINATIONS",
    volatile_columns,
    most_volatile
)

# ------------------------------------------------------------
# 4. MOST STABLE PRODUCT-STORE COMBINATIONS
# ------------------------------------------------------------

add_section("TOP 10 MOST STABLE PRODUCT-STORE COMBINATIONS")

most_stable = con.execute("""
    SELECT
        item_id,
        store_id,
        total_units,
        ROUND(avg_daily_sales, 4),
        ROUND(std_daily_sales, 4),
        ROUND(cv, 4)
    FROM product_store_volatility
    WHERE avg_daily_sales > 0
    ORDER BY cv ASC
    LIMIT 10
""").fetchall()

display_rows(
    "TOP 10 MOST STABLE COMBINATIONS",
    volatile_columns,
    most_stable
)
add_rows(
    "TOP 10 MOST STABLE COMBINATIONS",
    volatile_columns,
    most_stable
)

# ------------------------------------------------------------
# 5. VOLATILITY CLASSIFICATION
# ------------------------------------------------------------

add_section("DEMAND VOLATILITY CLASSIFICATION")

classification = con.execute("""
    SELECT
        CASE
            WHEN cv < 0.50 THEN 'Low Volatility'
            WHEN cv < 1.00 THEN 'Moderate Volatility'
            ELSE 'High Volatility'
        END AS volatility_level,
        COUNT(*) AS combinations,
        SUM(total_units) AS total_units,
        ROUND(AVG(cv), 4) AS avg_cv
    FROM product_store_volatility
    WHERE cv IS NOT NULL
    GROUP BY volatility_level
    ORDER BY
        CASE volatility_level
            WHEN 'Low Volatility' THEN 1
            WHEN 'Moderate Volatility' THEN 2
            ELSE 3
        END
""").fetchall()

classification_columns = [
    "Volatility", "Combinations", "Total Units", "Average CV"
]

display_rows(
    "VOLATILITY CLASSIFICATION SUMMARY",
    classification_columns,
    classification
)
add_rows(
    "VOLATILITY CLASSIFICATION SUMMARY",
    classification_columns,
    classification
)

# ------------------------------------------------------------
# 6. CATEGORY-WISE VOLATILITY
# ------------------------------------------------------------

add_section("CATEGORY-WISE SALES VOLATILITY")

category_results = con.execute("""
    SELECT
        cat_id,
        COUNT(*) AS combinations,
        SUM(total_units) AS total_units,
        ROUND(AVG(avg_daily_sales), 4) AS avg_daily_sales,
        ROUND(AVG(cv), 4) AS avg_cv
    FROM product_store_volatility
    GROUP BY cat_id
    ORDER BY avg_cv DESC
""").fetchall()

category_columns = [
    "Category", "Combinations", "Total Units",
    "Avg Daily Sales", "Average CV"
]

display_rows(
    "CATEGORY-WISE VOLATILITY",
    category_columns,
    category_results
)
add_rows(
    "CATEGORY-WISE VOLATILITY",
    category_columns,
    category_results
)

# ------------------------------------------------------------
# 7. STORE-WISE VOLATILITY
# ------------------------------------------------------------

add_section("STORE-WISE SALES VOLATILITY")

store_results = con.execute("""
    SELECT
        store_id,
        COUNT(*) AS combinations,
        SUM(total_units) AS total_units,
        ROUND(AVG(avg_daily_sales), 4) AS avg_daily_sales,
        ROUND(AVG(cv), 4) AS avg_cv
    FROM product_store_volatility
    GROUP BY store_id
    ORDER BY avg_cv DESC
""").fetchall()

store_columns = [
    "Store", "Combinations", "Total Units",
    "Avg Daily Sales", "Average CV"
]

display_rows(
    "STORE-WISE VOLATILITY",
    store_columns,
    store_results
)
add_rows(
    "STORE-WISE VOLATILITY",
    store_columns,
    store_results
)

# ------------------------------------------------------------
# 8. DEPARTMENT-WISE VOLATILITY
# ------------------------------------------------------------

add_section("DEPARTMENT-WISE SALES VOLATILITY")

department_results = con.execute("""
    SELECT
        dept_id,
        COUNT(*) AS combinations,
        SUM(total_units) AS total_units,
        ROUND(AVG(avg_daily_sales), 4) AS avg_daily_sales,
        ROUND(AVG(cv), 4) AS avg_cv
    FROM product_store_volatility
    GROUP BY dept_id
    ORDER BY avg_cv DESC
""").fetchall()

department_columns = [
    "Department", "Combinations", "Total Units",
    "Avg Daily Sales", "Average CV"
]

display_rows(
    "DEPARTMENT-WISE VOLATILITY",
    department_columns,
    department_results
)
add_rows(
    "DEPARTMENT-WISE VOLATILITY",
    department_columns,
    department_results
)

# ------------------------------------------------------------
# 9. METHODOLOGY AND BUSINESS NOTES
# ------------------------------------------------------------

add_section("METHODOLOGY AND BUSINESS NOTES")

notes = [
    "Volatility is calculated using daily units sold for each product-store combination.",
    "All observed days, including zero-sales days, are included.",
    "Average daily sales = total units divided by observation days.",
    "Standard deviation measures the spread of daily sales.",
    "Coefficient of Variation (CV) = standard deviation / average daily sales.",
    "Lower CV indicates more consistent relative sales.",
    "Higher CV indicates more variable relative sales.",
    "Low volatility: CV below 0.50.",
    "Moderate volatility: CV from 0.50 up to but not including 1.00.",
    "High volatility: CV equal to or above 1.00.",
    "These thresholds are exploratory analytical bands, not universal standards.",
    "CV is undefined when average sales are zero.",
    "Category and store average CV values are unweighted averages of combinations.",
    "High volatility does not necessarily indicate poor product performance.",
    "Observed sales volatility does not confirm stockouts or inventory shortages."
]

for note in notes:
    print("- " + note)
    report.append("- " + note)

# ------------------------------------------------------------
# 10. SAVE REPORT
# ------------------------------------------------------------

report_path = REPORT_DIR / "sales_volatility_analysis.txt"

report.append("")
report.append("=" * 110)
report.append("SALES VOLATILITY ANALYSIS COMPLETED")
report.append("=" * 110)

report_path.write_text("\n".join(report), encoding="utf-8")

con.close()

print("\n" + "=" * 110)
print("SALES VOLATILITY ANALYSIS COMPLETED")
print("=" * 110)
print(f"Report saved: {report_path}")
