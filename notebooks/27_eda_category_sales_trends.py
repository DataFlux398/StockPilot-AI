
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI - CATEGORY-LEVEL SALES TRENDS ANALYSIS
# Period: Complete calendar years 2012-2015
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "processed" / "sales_price_integrated"
REPORT_DIR = BASE_DIR / "reports"
TEMP_DIR = BASE_DIR / "temp" / "duckdb"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

REPORT_FILE = REPORT_DIR / "category_sales_trends_analysis.txt"

YEAR_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2012, 2016)
]

for file in YEAR_FILES:
    if not file.exists():
        raise FileNotFoundError(f"Missing data file: {file}")

con = duckdb.connect()
con.execute("SET memory_limit='1GB'")
con.execute("SET threads=2")
con.execute(f"SET temp_directory='{TEMP_DIR.as_posix()}'")

parquet_paths = ", ".join(
    "'" + str(file).replace("\\", "/").replace("'", "''") + "'"
    for file in YEAR_FILES
)

con.execute(f"""
    CREATE OR REPLACE VIEW sales AS
    SELECT *
    FROM read_parquet([{parquet_paths}], union_by_name=true)
""")

con.execute("""
    CREATE OR REPLACE VIEW category_daily AS
    SELECT
        cat_id AS category,
        CAST(date AS DATE) AS sales_date,
        SUM(units_sold) AS total_units
    FROM sales
    GROUP BY cat_id, CAST(date AS DATE)
""")

lines = []

def add(text=""):
    print(text)
    lines.append(str(text))

def section(title):
    add()
    add(title)
    add("-" * 110)

try:
    add("=" * 110)
    add("STOCKPILOT AI - CATEGORY-LEVEL SALES TRENDS ANALYSIS")
    add("=" * 110)

    # --------------------------------------------------------
    # OVERALL VALIDATION
    # --------------------------------------------------------

    overall = con.execute("""
        SELECT
            COUNT(*),
            SUM(units_sold),
            COUNT(DISTINCT cat_id),
            COUNT(DISTINCT item_id),
            COUNT(DISTINCT store_id),
            COUNT(DISTINCT date)
        FROM sales
    """).fetchone()

    total_records, total_units, categories, products, stores, days = overall

    add(f"Total records                 : {total_records:,}")
    add(f"Total units sold              : {total_units:,}")
    add(f"Unique categories             : {categories}")
    add(f"Unique products               : {products:,}")
    add(f"Unique stores                 : {stores}")
    add(f"Selling days                  : {days:,}")

    # --------------------------------------------------------
    # OVERALL CATEGORY PERFORMANCE
    # --------------------------------------------------------

    section("OVERALL CATEGORY PERFORMANCE")

    rows = con.execute("""
        WITH category_summary AS (
            SELECT
                cat_id,
                COUNT(DISTINCT item_id) AS products,
                COUNT(DISTINCT store_id) AS stores,
                SUM(units_sold) AS total_units
            FROM sales
            GROUP BY cat_id
        )
        SELECT
            cat_id,
            products,
            stores,
            total_units,
            ROUND(100.0 * total_units / SUM(total_units) OVER(), 2),
            ROUND(total_units * 1.0 / ?, 2)
        FROM category_summary
        ORDER BY total_units DESC
    """, [days]).fetchall()

    add("Category | Products | Stores | Total Units | Sales Share % | Average Daily Units")
    add("-" * 110)

    for r in rows:
        add(f"{r[0]} | {r[1]} | {r[2]} | {r[3]:,} | {r[4]} | {r[5]}")

    # --------------------------------------------------------
    # YEARLY CATEGORY PERFORMANCE
    # --------------------------------------------------------

    section("YEARLY CATEGORY SALES PERFORMANCE")

    rows = con.execute("""
        SELECT
            cat_id,
            EXTRACT(YEAR FROM CAST(date AS DATE)) AS year,
            SUM(units_sold) AS total_units,
            COUNT(DISTINCT date) AS selling_days,
            ROUND(
                SUM(units_sold) * 1.0 /
                COUNT(DISTINCT date), 2
            ) AS average_daily_units
        FROM sales
        GROUP BY cat_id, EXTRACT(YEAR FROM CAST(date AS DATE))
        ORDER BY year, total_units DESC
    """).fetchall()

    add("Category | Year | Total Units | Selling Days | Average Daily Units")
    add("-" * 110)

    for r in rows:
        add(f"{r[0]} | {int(r[1])} | {r[2]:,} | {r[3]} | {r[4]}")

    # --------------------------------------------------------
    # YEAR-OVER-YEAR GROWTH
    # --------------------------------------------------------

    section("CATEGORY-WISE YEAR-OVER-YEAR GROWTH")

    rows = con.execute("""
        WITH yearly AS (
            SELECT
                cat_id,
                EXTRACT(YEAR FROM CAST(date AS DATE)) AS year,
                SUM(units_sold) AS total_units
            FROM sales
            GROUP BY cat_id, EXTRACT(YEAR FROM CAST(date AS DATE))
        ),
        growth AS (
            SELECT
                cat_id,
                year,
                total_units,
                LAG(total_units) OVER (
                    PARTITION BY cat_id ORDER BY year
                ) AS previous_units
            FROM yearly
        )
        SELECT
            cat_id,
            year,
            total_units,
            previous_units,
            ROUND(
                100.0 * (total_units - previous_units) /
                NULLIF(previous_units, 0), 2
            ) AS growth_pct
        FROM growth
        ORDER BY cat_id, year
    """).fetchall()

    add("Category | Year | Current Units | Previous Year Units | YoY Growth %")
    add("-" * 110)

    for r in rows:
        add(f"{r[0]} | {int(r[1])} | {r[2]:,} | {r[3]} | {r[4]}")

    # --------------------------------------------------------
    # MONTHLY CATEGORY TRENDS
    # --------------------------------------------------------

    section("MONTHLY CATEGORY SALES TRENDS")

    rows = con.execute("""
        SELECT
            cat_id,
            EXTRACT(MONTH FROM CAST(date AS DATE)) AS month_no,
            STRFTIME(CAST(date AS DATE), '%B') AS month_name,
            SUM(units_sold) AS total_units,
            COUNT(DISTINCT date) AS selling_days,
            ROUND(
                SUM(units_sold) * 1.0 /
                COUNT(DISTINCT date), 2
            ) AS average_daily_units
        FROM sales
        GROUP BY
            cat_id,
            EXTRACT(MONTH FROM CAST(date AS DATE)),
            STRFTIME(CAST(date AS DATE), '%B')
        ORDER BY cat_id, month_no
    """).fetchall()

    add("Category | Month | Total Units | Selling Days | Average Daily Units")
    add("-" * 110)

    for r in rows:
        add(f"{r[0]} | {r[2]} | {r[3]:,} | {r[4]} | {r[5]}")

    # --------------------------------------------------------
    # HIGHEST AND LOWEST MONTH
    # --------------------------------------------------------

    section("HIGHEST AND LOWEST SALES MONTH BY CATEGORY")

    rows = con.execute("""
        WITH monthly AS (
            SELECT
                cat_id,
                EXTRACT(MONTH FROM CAST(date AS DATE)) AS month_no,
                STRFTIME(CAST(date AS DATE), '%B') AS month_name,
                SUM(units_sold) AS total_units
            FROM sales
            GROUP BY
                cat_id,
                EXTRACT(MONTH FROM CAST(date AS DATE)),
                STRFTIME(CAST(date AS DATE), '%B')
        ),
        ranked AS (
            SELECT *,
                ROW_NUMBER() OVER (
                    PARTITION BY cat_id
                    ORDER BY total_units DESC, month_no
                ) AS highest_rank,
                ROW_NUMBER() OVER (
                    PARTITION BY cat_id
                    ORDER BY total_units ASC, month_no
                ) AS lowest_rank
            FROM monthly
        )
        SELECT
            cat_id,
            MAX(CASE WHEN highest_rank = 1 THEN month_name END),
            MAX(CASE WHEN highest_rank = 1 THEN total_units END),
            MAX(CASE WHEN lowest_rank = 1 THEN month_name END),
            MAX(CASE WHEN lowest_rank = 1 THEN total_units END)
        FROM ranked
        GROUP BY cat_id
        ORDER BY cat_id
    """).fetchall()

    add("Category | Highest Month | Highest Units | Lowest Month | Lowest Units")
    add("-" * 110)

    for r in rows:
        add(f"{r[0]} | {r[1]} | {r[2]:,} | {r[3]} | {r[4]:,}")

    # --------------------------------------------------------
    # CATEGORY PERFORMANCE ACROSS STORES
    # --------------------------------------------------------

    section("CATEGORY PERFORMANCE ACROSS STORES")

    rows = con.execute("""
        WITH store_category AS (
            SELECT
                store_id,
                cat_id,
                SUM(units_sold) AS total_units,
                COUNT(DISTINCT date) AS selling_days
            FROM sales
            GROUP BY store_id, cat_id
        ),
        ranked AS (
            SELECT
                *,
                ROUND(
                    total_units * 1.0 / selling_days, 2
                ) AS average_daily_units,
                RANK() OVER (
                    PARTITION BY store_id
                    ORDER BY total_units DESC
                ) AS category_rank
            FROM store_category
        )
        SELECT
            store_id,
            cat_id,
            total_units,
            average_daily_units,
            category_rank
        FROM ranked
        ORDER BY store_id, category_rank
    """).fetchall()

    add("Store | Category | Total Units | Average Daily Units | Rank")
    add("-" * 110)

    for r in rows:
        add(f"{r[0]} | {r[1]} | {r[2]:,} | {r[3]} | {r[4]}")

    # --------------------------------------------------------
    # CATEGORY GROWTH CLASSIFICATION
    # --------------------------------------------------------

    section("CATEGORY GROWTH CLASSIFICATION")

    rows = con.execute("""
        WITH yearly AS (
            SELECT
                cat_id,
                EXTRACT(YEAR FROM CAST(date AS DATE)) AS year,
                SUM(units_sold) AS total_units
            FROM sales
            GROUP BY cat_id, EXTRACT(YEAR FROM CAST(date AS DATE))
        ),
        endpoints AS (
            SELECT
                cat_id,
                SUM(CASE WHEN year = 2012 THEN total_units END) AS units_2012,
                SUM(CASE WHEN year = 2015 THEN total_units END) AS units_2015
            FROM yearly
            GROUP BY cat_id
        )
        SELECT
            cat_id,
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
        FROM endpoints
        ORDER BY growth_pct DESC
    """).fetchall()

    add("Category | 2012 Units | 2015 Units | Growth % | Trend")
    add("-" * 110)

    for r in rows:
        add(f"{r[0]} | {r[1]:,} | {r[2]:,} | {r[3]} | {r[4]}")

    # --------------------------------------------------------
    # VALIDATION
    # --------------------------------------------------------

    section("FINAL VALIDATION")

    category_check = con.execute("""
        SELECT
            COUNT(DISTINCT cat_id),
            COUNT(DISTINCT item_id),
            COUNT(DISTINCT store_id),
            SUM(units_sold),
            COUNT(DISTINCT date)
        FROM sales
    """).fetchone()

    checks = [
        ("Category count is 3", category_check[0] == 3),
        ("Product count is 3,049", category_check[1] == 3049),
        ("Store count is 10", category_check[2] == 10),
        ("Total units match", category_check[3] == 52088177),
        ("Selling days equal 1,461", category_check[4] == 1461),
    ]

    for name, passed in checks:
        add(f"{name}: {'PASS' if passed else 'FAIL'}")

    if not all(passed for _, passed in checks):
        raise ValueError("Final validation failed. Review the results.")

    # --------------------------------------------------------
    # METHODOLOGY
    # --------------------------------------------------------

    section("ANALYSIS METHODOLOGY AND NOTES")

    notes = [
        "- Analysis covers complete calendar years 2012 through 2015.",
        "- Three categories are analyzed: FOODS, HOUSEHOLD and HOBBIES.",
        "- Category totals aggregate sales across products and stores.",
        "- Category sales share is calculated against total units sold.",
        "- Average daily units use distinct selling dates.",
        "- Year-over-year growth compares each year with the preceding year.",
        "- Monthly results combine the same calendar month across four years.",
        "- Store-level category rankings are calculated separately for each store.",
        "- Growth classification compares 2012 and 2015 total units.",
        "- Endpoint growth does not prove a continuous trend.",
        "- Sales volume does not represent revenue or profit.",
        "- Sales performance does not establish inventory availability or stockout status.",
    ]

    for note in notes:
        add(note)

    add()
    add("=" * 110)
    add("CATEGORY-LEVEL SALES TRENDS ANALYSIS COMPLETED")
    add("=" * 110)

    REPORT_FILE.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nReport saved: {REPORT_FILE}")

finally:
    con.close()
