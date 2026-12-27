
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# STORE-LEVEL SALES TRENDS ANALYSIS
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
    CREATE OR REPLACE VIEW store_sales_data AS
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
print("STOCKPILOT AI - STORE-LEVEL SALES TRENDS ANALYSIS")
print("=" * 110)

# ------------------------------------------------------------
# 1. OVERALL VALIDATION
# ------------------------------------------------------------

add_section("OVERALL DATA SUMMARY")

overall = con.execute("""
    SELECT
        COUNT(*) AS total_records,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT store_id) AS stores,
        COUNT(DISTINCT item_id) AS products,
        COUNT(DISTINCT date) AS selling_days,
        MIN(date) AS first_date,
        MAX(date) AS last_date
    FROM store_sales_data
""").fetchone()

summary = [
    ("Total records", f"{overall[0]:,}"),
    ("Total units sold", f"{overall[1]:,}"),
    ("Unique stores", f"{overall[2]:,}"),
    ("Unique products", f"{overall[3]:,}"),
    ("Selling days", f"{overall[4]:,}"),
    ("First date", overall[5]),
    ("Last date", overall[6])
]

for label, value in summary:
    line = f"{label:<30}: {value}"
    print(line)
    report.append(line)

# ------------------------------------------------------------
# 2. YEARLY STORE SALES
# ------------------------------------------------------------

add_section("YEARLY STORE SALES PERFORMANCE")

yearly = con.execute("""
    SELECT
        store_id,
        year,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT date) AS selling_days,
        ROUND(
            SUM(units_sold) /
            NULLIF(COUNT(DISTINCT date), 0), 2
        ) AS avg_daily_units
    FROM store_sales_data
    GROUP BY store_id, year
    ORDER BY year, total_units DESC
""").fetchall()

yearly_columns = [
    "Store", "Year", "Total Units",
    "Selling Days", "Average Daily Units"
]

display_rows("YEARLY STORE SALES PERFORMANCE", yearly_columns, yearly)
add_rows("YEARLY STORE SALES PERFORMANCE", yearly_columns, yearly)

# ------------------------------------------------------------
# 3. YEAR-OVER-YEAR GROWTH
# ------------------------------------------------------------

add_section("STORE-WISE YEAR-OVER-YEAR GROWTH")

yoy = con.execute("""
    WITH yearly_sales AS (
        SELECT
            store_id,
            year,
            SUM(units_sold) AS total_units
        FROM store_sales_data
        GROUP BY store_id, year
    )
    SELECT
        store_id,
        year,
        total_units,
        LAG(total_units) OVER (
            PARTITION BY store_id
            ORDER BY year
        ) AS previous_year_units,
        ROUND(
            100.0 * (
                total_units -
                LAG(total_units) OVER (
                    PARTITION BY store_id
                    ORDER BY year
                )
            ) /
            NULLIF(
                LAG(total_units) OVER (
                    PARTITION BY store_id
                    ORDER BY year
                ), 0
            ), 2
        ) AS yoy_growth_pct
    FROM yearly_sales
    ORDER BY store_id, year
""").fetchall()

yoy_columns = [
    "Store", "Year", "Current Units",
    "Previous Year Units", "YoY Growth %"
]

display_rows("STORE-WISE YEAR-OVER-YEAR GROWTH", yoy_columns, yoy)
add_rows("STORE-WISE YEAR-OVER-YEAR GROWTH", yoy_columns, yoy)

# ------------------------------------------------------------
# 4. MONTHLY STORE SALES
# ------------------------------------------------------------

add_section("MONTHLY STORE SALES TRENDS")

monthly = con.execute("""
    SELECT
        store_id,
        EXTRACT(MONTH FROM date) AS month_number,
        STRFTIME(date, '%B') AS month_name,
        SUM(units_sold) AS total_units,
        COUNT(DISTINCT date) AS selling_days,
        ROUND(
            SUM(units_sold) /
            NULLIF(COUNT(DISTINCT date), 0), 2
        ) AS avg_daily_units
    FROM store_sales_data
    GROUP BY store_id, month_number, month_name
    ORDER BY store_id, month_number
""").fetchall()

monthly_columns = [
    "Store", "Month No.", "Month",
    "Total Units", "Selling Days", "Average Daily Units"
]

display_rows("MONTHLY STORE SALES TRENDS", monthly_columns, monthly)
add_rows("MONTHLY STORE SALES TRENDS", monthly_columns, monthly)

# ------------------------------------------------------------
# 5. HIGHEST AND LOWEST SALES MONTH PER STORE
# ------------------------------------------------------------

add_section("HIGHEST AND LOWEST SALES MONTH BY STORE")

monthly_extremes = con.execute("""
    WITH monthly_sales AS (
        SELECT
            store_id,
            EXTRACT(MONTH FROM date) AS month_number,
            STRFTIME(date, '%B') AS month_name,
            SUM(units_sold) AS total_units,
            COUNT(DISTINCT date) AS selling_days
        FROM store_sales_data
        GROUP BY store_id, month_number, month_name
    ),
    ranked AS (
        SELECT
            *,
            ROW_NUMBER() OVER (
                PARTITION BY store_id
                ORDER BY total_units DESC, month_number
            ) AS highest_rank,
            ROW_NUMBER() OVER (
                PARTITION BY store_id
                ORDER BY total_units ASC, month_number
            ) AS lowest_rank
        FROM monthly_sales
    )
    SELECT
        store_id,
        MAX(CASE WHEN highest_rank = 1 THEN month_name END),
        MAX(CASE WHEN highest_rank = 1 THEN total_units END),
        MAX(CASE WHEN lowest_rank = 1 THEN month_name END),
        MAX(CASE WHEN lowest_rank = 1 THEN total_units END)
    FROM ranked
    GROUP BY store_id
    ORDER BY store_id
""").fetchall()

extreme_columns = [
    "Store", "Highest Sales Month", "Highest Units",
    "Lowest Sales Month", "Lowest Units"
]

display_rows(
    "HIGHEST AND LOWEST SALES MONTH BY STORE",
    extreme_columns,
    monthly_extremes
)
add_rows(
    "HIGHEST AND LOWEST SALES MONTH BY STORE",
    extreme_columns,
    monthly_extremes
)

# ------------------------------------------------------------
# 6. BEST AND WEAKEST STORES BY YEAR
# ------------------------------------------------------------

add_section("BEST AND WEAKEST PERFORMING STORES BY YEAR")

store_ranking = con.execute("""
    WITH yearly_store AS (
        SELECT
            year,
            store_id,
            SUM(units_sold) AS total_units
        FROM store_sales_data
        GROUP BY year, store_id
    ),
    ranked AS (
        SELECT
            *,
            ROW_NUMBER() OVER (
                PARTITION BY year
                ORDER BY total_units DESC, store_id
            ) AS highest_rank,
            ROW_NUMBER() OVER (
                PARTITION BY year
                ORDER BY total_units ASC, store_id
            ) AS lowest_rank
        FROM yearly_store
    )
    SELECT
        year,
        MAX(CASE WHEN highest_rank = 1 THEN store_id END),
        MAX(CASE WHEN highest_rank = 1 THEN total_units END),
        MAX(CASE WHEN lowest_rank = 1 THEN store_id END),
        MAX(CASE WHEN lowest_rank = 1 THEN total_units END)
    FROM ranked
    GROUP BY year
    ORDER BY year
""").fetchall()

ranking_columns = [
    "Year", "Highest Store", "Highest Units",
    "Lowest Store", "Lowest Units"
]

display_rows(
    "BEST AND WEAKEST STORES BY YEAR",
    ranking_columns,
    store_ranking
)
add_rows(
    "BEST AND WEAKEST STORES BY YEAR",
    ranking_columns,
    store_ranking
)

# ------------------------------------------------------------
# 7. STORE GROWTH CLASSIFICATION
# Compare 2012 with 2015
# ------------------------------------------------------------

add_section("STORE GROWTH CLASSIFICATION: 2012 TO 2015")

growth_classification = con.execute("""
    WITH yearly_store AS (
        SELECT
            store_id,
            year,
            SUM(units_sold) AS total_units
        FROM store_sales_data
        GROUP BY store_id, year
    ),
    comparison AS (
        SELECT
            store_id,
            MAX(CASE WHEN year = 2012 THEN total_units END) AS units_2012,
            MAX(CASE WHEN year = 2015 THEN total_units END) AS units_2015
        FROM yearly_store
        GROUP BY store_id
    )
    SELECT
        store_id,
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
    "Store", "2012 Units", "2015 Units",
    "Growth %", "Trend"
]

display_rows(
    "STORE GROWTH CLASSIFICATION",
    growth_columns,
    growth_classification
)
add_rows(
    "STORE GROWTH CLASSIFICATION",
    growth_columns,
    growth_classification
)

# ------------------------------------------------------------
# 8. METHODOLOGY
# ------------------------------------------------------------

add_section("METHODOLOGY AND BUSINESS NOTES")

notes = [
    "Analysis covers complete calendar years 2012 through 2015.",
    "Each store's daily sales are aggregated across all products.",
    "Average daily units are calculated using actual distinct selling dates.",
    "Year-over-year growth compares a year with the immediately preceding year.",
    "Monthly results combine the same calendar month across all four years.",
    "Highest and lowest monthly results are based on combined monthly units.",
    "Growth classification compares 2012 and 2015 total units.",
    "Growing means 2015 sales exceed 2012 sales.",
    "Declining means 2015 sales are below 2012 sales.",
    "Stable means both endpoint totals are equal.",
    "Endpoint growth does not prove a continuous upward or downward trend.",
    "Sales trends do not establish inventory availability or stockout status.",
    "Observed sales may be affected by demand, price, availability, and other factors."
]

for note in notes:
    print("- " + note)
    report.append("- " + note)

# ------------------------------------------------------------
# 9. SAVE REPORT
# ------------------------------------------------------------

report_path = REPORT_DIR / "store_sales_trends_analysis.txt"

report.append("")
report.append("=" * 110)
report.append("STORE-LEVEL SALES TRENDS ANALYSIS COMPLETED")
report.append("=" * 110)

report_path.write_text("\n".join(report), encoding="utf-8")

con.close()

print("\n" + "=" * 110)
print("STORE-LEVEL SALES TRENDS ANALYSIS COMPLETED")
print("=" * 110)
print(f"Report saved: {report_path}")
