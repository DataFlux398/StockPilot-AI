
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# DEPARTMENT-LEVEL SALES TRENDS ANALYSIS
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
    CREATE OR REPLACE VIEW department_sales_data AS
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
print("STOCKPILOT AI - DEPARTMENT-LEVEL SALES TRENDS ANALYSIS")
print("=" * 110)

# ------------------------------------------------------------
# 1. OVERALL VALIDATION
# ------------------------------------------------------------

add_section("OVERALL DATA SUMMARY")

overall = con.execute("""
    SELECT
        COUNT(*) AS total_records,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT dept_id) AS departments,
        COUNT(DISTINCT item_id) AS products,
        COUNT(DISTINCT store_id) AS stores,
        COUNT(DISTINCT date) AS selling_days
    FROM department_sales_data
""").fetchone()

summary = [
    ("Total records", f"{overall[0]:,}"),
    ("Total units sold", f"{overall[1]:,}"),
    ("Unique departments", f"{overall[2]:,}"),
    ("Unique products", f"{overall[3]:,}"),
    ("Unique stores", f"{overall[4]:,}"),
    ("Selling days", f"{overall[5]:,}")
]

for label, value in summary:
    line = f"{label:<30}: {value}"
    print(line)
    report.append(line)

# ------------------------------------------------------------
# 2. OVERALL DEPARTMENT PERFORMANCE
# ------------------------------------------------------------

add_section("OVERALL DEPARTMENT PERFORMANCE")

department_overall = con.execute("""
    WITH department_totals AS (
        SELECT
            dept_id,
            cat_id,
            SUM(units_sold) AS total_units,
            COUNT(DISTINCT item_id) AS products,
            COUNT(DISTINCT store_id) AS stores,
            COUNT(DISTINCT date) AS selling_days
        FROM department_sales_data
        GROUP BY dept_id, cat_id
    ),
    grand_total AS (
        SELECT SUM(total_units) AS all_units
        FROM department_totals
    )
    SELECT
        d.dept_id,
        d.cat_id,
        d.products,
        d.stores,
        d.total_units,
        ROUND(
            100.0 * d.total_units /
            NULLIF(g.all_units, 0), 2
        ) AS sales_share_pct,
        ROUND(
            d.total_units /
            NULLIF(d.selling_days, 0), 2
        ) AS avg_daily_units
    FROM department_totals d
    CROSS JOIN grand_total g
    ORDER BY d.total_units DESC
""").fetchall()

overall_columns = [
    "Department", "Category", "Products", "Stores",
    "Total Units", "Sales Share %", "Average Daily Units"
]

display_rows(
    "OVERALL DEPARTMENT PERFORMANCE",
    overall_columns,
    department_overall
)
add_rows(
    "OVERALL DEPARTMENT PERFORMANCE",
    overall_columns,
    department_overall
)

# ------------------------------------------------------------
# 3. YEARLY DEPARTMENT PERFORMANCE
# ------------------------------------------------------------

add_section("YEARLY DEPARTMENT SALES PERFORMANCE")

yearly = con.execute("""
    SELECT
        dept_id,
        year,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT date) AS selling_days,
        ROUND(
            SUM(units_sold) /
            NULLIF(COUNT(DISTINCT date), 0), 2
        ) AS avg_daily_units
    FROM department_sales_data
    GROUP BY dept_id, year
    ORDER BY year, total_units DESC
""").fetchall()

yearly_columns = [
    "Department", "Year", "Total Units",
    "Selling Days", "Average Daily Units"
]

display_rows(
    "YEARLY DEPARTMENT SALES PERFORMANCE",
    yearly_columns,
    yearly
)
add_rows(
    "YEARLY DEPARTMENT SALES PERFORMANCE",
    yearly_columns,
    yearly
)

# ------------------------------------------------------------
# 4. YEAR-OVER-YEAR DEPARTMENT GROWTH
# ------------------------------------------------------------

add_section("DEPARTMENT-WISE YEAR-OVER-YEAR GROWTH")

yoy = con.execute("""
    WITH yearly_sales AS (
        SELECT
            dept_id,
            year,
            SUM(units_sold) AS total_units
        FROM department_sales_data
        GROUP BY dept_id, year
    ),
    comparison AS (
        SELECT
            dept_id,
            year,
            total_units,
            LAG(total_units) OVER (
                PARTITION BY dept_id
                ORDER BY year
            ) AS previous_year_units
        FROM yearly_sales
    )
    SELECT
        dept_id,
        year,
        total_units,
        previous_year_units,
        ROUND(
            100.0 * (total_units - previous_year_units) /
            NULLIF(previous_year_units, 0), 2
        ) AS yoy_growth_pct
    FROM comparison
    ORDER BY dept_id, year
""").fetchall()

yoy_columns = [
    "Department", "Year", "Current Units",
    "Previous Year Units", "YoY Growth %"
]

display_rows(
    "DEPARTMENT-WISE YEAR-OVER-YEAR GROWTH",
    yoy_columns,
    yoy
)
add_rows(
    "DEPARTMENT-WISE YEAR-OVER-YEAR GROWTH",
    yoy_columns,
    yoy
)

# ------------------------------------------------------------
# 5. MONTHLY DEPARTMENT SALES
# ------------------------------------------------------------

add_section("MONTHLY DEPARTMENT SALES TRENDS")

monthly = con.execute("""
    SELECT
        dept_id,
        EXTRACT(MONTH FROM date) AS month_number,
        STRFTIME(date, '%B') AS month_name,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT date) AS selling_days,
        ROUND(
            SUM(units_sold) /
            NULLIF(COUNT(DISTINCT date), 0), 2
        ) AS avg_daily_units
    FROM department_sales_data
    GROUP BY dept_id, month_number, month_name
    ORDER BY dept_id, month_number
""").fetchall()

monthly_columns = [
    "Department", "Month No.", "Month",
    "Total Units", "Selling Days", "Average Daily Units"
]

display_rows(
    "MONTHLY DEPARTMENT SALES TRENDS",
    monthly_columns,
    monthly
)
add_rows(
    "MONTHLY DEPARTMENT SALES TRENDS",
    monthly_columns,
    monthly
)

# ------------------------------------------------------------
# 6. HIGHEST AND LOWEST SALES MONTH BY DEPARTMENT
# ------------------------------------------------------------

add_section("HIGHEST AND LOWEST SALES MONTH BY DEPARTMENT")

monthly_extremes = con.execute("""
    WITH monthly_sales AS (
        SELECT
            dept_id,
            EXTRACT(MONTH FROM date) AS month_number,
            STRFTIME(date, '%B') AS month_name,
            SUM(units_sold) AS total_units
        FROM department_sales_data
        GROUP BY dept_id, month_number, month_name
    ),
    ranked AS (
        SELECT
            *,
            ROW_NUMBER() OVER (
                PARTITION BY dept_id
                ORDER BY total_units DESC, month_number
            ) AS highest_rank,
            ROW_NUMBER() OVER (
                PARTITION BY dept_id
                ORDER BY total_units ASC, month_number
            ) AS lowest_rank
        FROM monthly_sales
    )
    SELECT
        dept_id,
        MAX(CASE WHEN highest_rank = 1 THEN month_name END),
        MAX(CASE WHEN highest_rank = 1 THEN total_units END),
        MAX(CASE WHEN lowest_rank = 1 THEN month_name END),
        MAX(CASE WHEN lowest_rank = 1 THEN total_units END)
    FROM ranked
    GROUP BY dept_id
    ORDER BY dept_id
""").fetchall()

extreme_columns = [
    "Department", "Highest Sales Month", "Highest Units",
    "Lowest Sales Month", "Lowest Units"
]

display_rows(
    "HIGHEST AND LOWEST SALES MONTH BY DEPARTMENT",
    extreme_columns,
    monthly_extremes
)
add_rows(
    "HIGHEST AND LOWEST SALES MONTH BY DEPARTMENT",
    extreme_columns,
    monthly_extremes
)

# ------------------------------------------------------------
# 7. DEPARTMENT PERFORMANCE ACROSS STORES
# ------------------------------------------------------------

add_section("DEPARTMENT PERFORMANCE ACROSS STORES")

store_department = con.execute("""
    WITH department_store AS (
        SELECT
            store_id,
            dept_id,
            SUM(units_sold) AS total_units,
            COUNT(DISTINCT date) AS selling_days
        FROM department_sales_data
        GROUP BY store_id, dept_id
    ),
    ranked AS (
        SELECT
            *,
            ROW_NUMBER() OVER (
                PARTITION BY store_id
                ORDER BY total_units DESC, dept_id
            ) AS department_rank
        FROM department_store
    )
    SELECT
        store_id,
        dept_id,
        total_units,
        ROUND(
            total_units /
            NULLIF(selling_days, 0), 2
        ) AS avg_daily_units,
        department_rank
    FROM ranked
    ORDER BY store_id, department_rank
""").fetchall()

store_department_columns = [
    "Store", "Department", "Total Units",
    "Average Daily Units", "Rank"
]

display_rows(
    "DEPARTMENT PERFORMANCE ACROSS STORES",
    store_department_columns,
    store_department
)
add_rows(
    "DEPARTMENT PERFORMANCE ACROSS STORES",
    store_department_columns,
    store_department
)

# ------------------------------------------------------------
# 8. DEPARTMENT GROWTH: 2012 TO 2015
# ------------------------------------------------------------

add_section("DEPARTMENT GROWTH CLASSIFICATION: 2012 TO 2015")

growth = con.execute("""
    WITH yearly_department AS (
        SELECT
            dept_id,
            year,
            SUM(units_sold) AS total_units
        FROM department_sales_data
        GROUP BY dept_id, year
    ),
    comparison AS (
        SELECT
            dept_id,
            MAX(CASE WHEN year = 2012 THEN total_units END) AS units_2012,
            MAX(CASE WHEN year = 2015 THEN total_units END) AS units_2015
        FROM yearly_department
        GROUP BY dept_id
    )
    SELECT
        dept_id,
        units_2012,
        units_2015,
        ROUND(
            100.0 * (units_2015 - units_2012) /
            NULLIF(units_2012, 0), 2
        ) AS growth_pct,
        CASE
            WHEN units_2015 > units_2012 THEN 'Growing'
            WHEN units_2015 < units_2012 THEN 'Declining'
            ELSE 'Stable'
        END AS trend
    FROM comparison
    ORDER BY growth_pct DESC
""").fetchall()

growth_columns = [
    "Department", "2012 Units", "2015 Units",
    "Growth %", "Trend"
]

display_rows(
    "DEPARTMENT GROWTH CLASSIFICATION",
    growth_columns,
    growth
)
add_rows(
    "DEPARTMENT GROWTH CLASSIFICATION",
    growth_columns,
    growth
)

# ------------------------------------------------------------
# 9. METHODOLOGY AND BUSINESS NOTES
# ------------------------------------------------------------

add_section("METHODOLOGY AND BUSINESS NOTES")

notes = [
    "Analysis covers complete calendar years 2012 through 2015.",
    "The dataset contains seven departments across three categories.",
    "Department totals are aggregated across all stores and products.",
    "Department sales share is calculated against total sales units.",
    "Average daily units use distinct calendar dates.",
    "Year-over-year growth compares a department with the preceding year.",
    "Monthly results combine the same calendar month across four years.",
    "Store-level department rankings are calculated separately for each store.",
    "Growth classification compares 2012 and 2015 department sales.",
    "Endpoint growth does not prove a continuous upward or downward trend.",
    "Sales volume does not represent revenue or profit.",
    "Sales performance does not establish inventory availability or stockout status."
]

for note in notes:
    print("- " + note)
    report.append("- " + note)

# ------------------------------------------------------------
# 10. SAVE REPORT
# ------------------------------------------------------------

report_path = REPORT_DIR / "department_sales_trends_analysis.txt"

report.append("")
report.append("=" * 110)
report.append("DEPARTMENT-LEVEL SALES TRENDS ANALYSIS COMPLETED")
report.append("=" * 110)

report_path.write_text("\n".join(report), encoding="utf-8")

con.close()

print("\n" + "=" * 110)
print("DEPARTMENT-LEVEL SALES TRENDS ANALYSIS COMPLETED")
print("=" * 110)
print(f"Report saved: {report_path}")
