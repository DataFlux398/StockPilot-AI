
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# REVENUE GROWTH AND BUSINESS OPPORTUNITY ANALYSIS
# Complete years: 2012-2015
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "processed" / "sales_price_integrated"
REPORT_DIR = BASE_DIR / "reports"
TEMP_DIR = BASE_DIR / "temp" / "duckdb"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

REPORT_FILE = REPORT_DIR / "revenue_growth_analysis.txt"

YEAR_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2012, 2016)
]

for file in YEAR_FILES:
    if not file.exists():
        raise FileNotFoundError(f"Missing data file: {file}")

parquet_paths = ", ".join(
    "'" + str(file).replace("\\", "/").replace("'", "''") + "'"
    for file in YEAR_FILES
)

con = duckdb.connect()
con.execute("SET memory_limit='1GB'")
con.execute("SET threads=2")
con.execute(f"SET temp_directory='{TEMP_DIR.as_posix()}'")

con.execute(f"""
    CREATE OR REPLACE VIEW sales AS
    SELECT *
    FROM read_parquet([{parquet_paths}], union_by_name=true)
""")

con.execute("""
    CREATE OR REPLACE VIEW revenue_data AS
    SELECT
        *,
        CASE
            WHEN sell_price IS NOT NULL
            THEN units_sold * sell_price
            ELSE NULL
        END AS estimated_revenue
    FROM sales
""")

report = []

def add(text=""):
    print(text)
    report.append(str(text))

def section(title):
    add()
    add("=" * 110)
    add(title)
    add("=" * 110)

def fmt(value, decimals=2):
    if value is None:
        return "N/A"
    return f"{value:,.{decimals}f}"

try:
    add("=" * 110)
    add("STOCKPILOT AI - REVENUE GROWTH AND BUSINESS OPPORTUNITY ANALYSIS")
    add("=" * 110)

    # --------------------------------------------------------
    # 1. OVERALL REVENUE SUMMARY
    # --------------------------------------------------------

    section("OVERALL REVENUE SUMMARY")

    overall = con.execute("""
        SELECT
            COUNT(*) AS records,
            SUM(units_sold) AS units,
            SUM(estimated_revenue) AS revenue,
            COUNT(DISTINCT item_id) AS products,
            COUNT(DISTINCT store_id) AS stores,
            COUNT(DISTINCT date) AS selling_days,
            COUNT(*) FILTER (
                WHERE sell_price IS NULL AND units_sold > 0
            ) AS positive_sales_without_price
        FROM revenue_data
    """).fetchone()

    total_records = overall[0]
    total_units = overall[1]
    total_revenue = overall[2]

    add(f"Total records                  : {total_records:,}")
    add(f"Total units sold               : {total_units:,}")
    add(f"Total estimated revenue       : {fmt(total_revenue)}")
    add(f"Unique products                : {overall[3]:,}")
    add(f"Unique stores                  : {overall[4]:,}")
    add(f"Selling days                   : {overall[5]:,}")
    add(f"Positive sales without price   : {overall[6]:,}")

    # --------------------------------------------------------
    # 2. YEARLY REVENUE GROWTH
    # --------------------------------------------------------

    section("YEARLY REVENUE AND YEAR-OVER-YEAR GROWTH")

    yearly = con.execute("""
        WITH yearly_revenue AS (
            SELECT
                year,
                SUM(units_sold) AS units,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY year
        )
        SELECT
            year,
            units,
            revenue,
            LAG(revenue) OVER (ORDER BY year) AS previous_revenue,
            ROUND(
                100.0 * (
                    revenue - LAG(revenue) OVER (ORDER BY year)
                ) / NULLIF(
                    LAG(revenue) OVER (ORDER BY year), 0
                ), 2
            ) AS yoy_growth_pct
        FROM yearly_revenue
        ORDER BY year
    """).fetchall()

    add("Year | Units | Revenue | Previous Year Revenue | YoY Growth")
    add("-" * 110)

    for r in yearly:
        add(
            f"{r[0]} | {r[1]:,} | {fmt(r[2])} | "
            f"{fmt(r[3])} | "
            f"{fmt(r[4]) + '%' if r[4] is not None else 'N/A'}"
        )

    first_revenue = yearly[0][2]
    last_revenue = yearly[-1][2]

    endpoint_growth = (
        100.0 * (last_revenue - first_revenue) / first_revenue
        if first_revenue else None
    )

    cagr = (
        ((last_revenue / first_revenue) ** (1 / 3) - 1) * 100
        if first_revenue > 0 and last_revenue >= 0 else None
    )

    section("OVERALL REVENUE GROWTH SUMMARY")

    add(f"2012 revenue: {fmt(first_revenue)}")
    add(f"2015 revenue: {fmt(last_revenue)}")
    add(f"Absolute revenue increase: {fmt(last_revenue - first_revenue)}")
    add(f"Endpoint revenue growth: {fmt(endpoint_growth)}%")
    add(f"Revenue CAGR: {fmt(cagr)}%")

    # --------------------------------------------------------
    # 3. CATEGORY REVENUE GROWTH
    # --------------------------------------------------------

    section("CATEGORY-WISE REVENUE GROWTH")

    categories = con.execute("""
        WITH category_yearly AS (
            SELECT
                cat_id,
                year,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY cat_id, year
        ),
        category_pivot AS (
            SELECT
                cat_id,
                SUM(CASE WHEN year = 2012 THEN revenue ELSE 0 END) AS revenue_2012,
                SUM(CASE WHEN year = 2013 THEN revenue ELSE 0 END) AS revenue_2013,
                SUM(CASE WHEN year = 2014 THEN revenue ELSE 0 END) AS revenue_2014,
                SUM(CASE WHEN year = 2015 THEN revenue ELSE 0 END) AS revenue_2015
            FROM category_yearly
            GROUP BY cat_id
        )
        SELECT
            cat_id,
            revenue_2012,
            revenue_2013,
            revenue_2014,
            revenue_2015,
            ROUND(
                100.0 * (revenue_2015 - revenue_2012) /
                NULLIF(revenue_2012, 0), 2
            ) AS growth_pct,
            ROUND(
                100.0 * revenue_2015 /
                NULLIF(SUM(revenue_2015) OVER(), 0), 2
            ) AS revenue_share_2015
        FROM category_pivot
        ORDER BY growth_pct DESC
    """).fetchall()

    add("Category | 2012 | 2013 | 2014 | 2015 | Growth % | 2015 Share %")
    add("-" * 110)

    for r in categories:
        add(
            f"{r[0]} | {fmt(r[1])} | {fmt(r[2])} | "
            f"{fmt(r[3])} | {fmt(r[4])} | "
            f"{fmt(r[5])}% | {fmt(r[6])}%"
        )

    # --------------------------------------------------------
    # 4. DEPARTMENT REVENUE GROWTH
    # --------------------------------------------------------

    section("DEPARTMENT-WISE REVENUE GROWTH")

    departments = con.execute("""
        WITH department_yearly AS (
            SELECT
                dept_id,
                cat_id,
                year,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY dept_id, cat_id, year
        ),
        department_pivot AS (
            SELECT
                dept_id,
                cat_id,
                SUM(CASE WHEN year = 2012 THEN revenue ELSE 0 END) AS revenue_2012,
                SUM(CASE WHEN year = 2015 THEN revenue ELSE 0 END) AS revenue_2015
            FROM department_yearly
            GROUP BY dept_id, cat_id
        )
        SELECT
            dept_id,
            cat_id,
            revenue_2012,
            revenue_2015,
            ROUND(
                100.0 * (revenue_2015 - revenue_2012) /
                NULLIF(revenue_2012, 0), 2
            ) AS growth_pct,
            ROUND(
                100.0 * revenue_2015 /
                NULLIF(SUM(revenue_2015) OVER(), 0), 2
            ) AS revenue_share_2015
        FROM department_pivot
        ORDER BY growth_pct DESC
    """).fetchall()

    add("Department | Category | 2012 Revenue | 2015 Revenue | Growth % | 2015 Share %")
    add("-" * 110)

    for r in departments:
        add(
            f"{r[0]} | {r[1]} | {fmt(r[2])} | "
            f"{fmt(r[3])} | {fmt(r[4])}% | {fmt(r[5])}%"
        )

    # --------------------------------------------------------
    # 5. STORE REVENUE GROWTH
    # --------------------------------------------------------

    section("STORE-WISE REVENUE GROWTH")

    stores = con.execute("""
        WITH store_yearly AS (
            SELECT
                store_id,
                state_id,
                year,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY store_id, state_id, year
        ),
        store_pivot AS (
            SELECT
                store_id,
                state_id,
                SUM(CASE WHEN year = 2012 THEN revenue ELSE 0 END) AS revenue_2012,
                SUM(CASE WHEN year = 2015 THEN revenue ELSE 0 END) AS revenue_2015
            FROM store_yearly
            GROUP BY store_id, state_id
        )
        SELECT
            store_id,
            state_id,
            revenue_2012,
            revenue_2015,
            ROUND(
                100.0 * (revenue_2015 - revenue_2012) /
                NULLIF(revenue_2012, 0), 2
            ) AS growth_pct,
            revenue_2015 - revenue_2012 AS revenue_change
        FROM store_pivot
        ORDER BY growth_pct DESC
    """).fetchall()

    add("Store | State | 2012 Revenue | 2015 Revenue | Growth % | Revenue Change")
    add("-" * 110)

    for r in stores:
        add(
            f"{r[0]} | {r[1]} | {fmt(r[2])} | "
            f"{fmt(r[3])} | {fmt(r[4])}% | {fmt(r[5])}"
        )

    # --------------------------------------------------------
    # 6. TOP 10 GROWING PRODUCTS
    # --------------------------------------------------------

    section("TOP 10 GROWING PRODUCTS BY REVENUE")

    add("Eligibility: 2012 baseline revenue must be at least 100 dataset price units.")

    growing = con.execute("""
        WITH product_yearly AS (
            SELECT
                item_id,
                dept_id,
                cat_id,
                year,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY item_id, dept_id, cat_id, year
        ),
        product_pivot AS (
            SELECT
                item_id,
                dept_id,
                cat_id,
                SUM(CASE WHEN year = 2012 THEN revenue ELSE 0 END) AS revenue_2012,
                SUM(CASE WHEN year = 2015 THEN revenue ELSE 0 END) AS revenue_2015
            FROM product_yearly
            GROUP BY item_id, dept_id, cat_id
        )
        SELECT
            item_id,
            dept_id,
            cat_id,
            revenue_2012,
            revenue_2015,
            ROUND(
                100.0 * (revenue_2015 - revenue_2012) /
                NULLIF(revenue_2012, 0), 2
            ) AS growth_pct
        FROM product_pivot
        WHERE revenue_2012 >= 100
          AND revenue_2015 > revenue_2012
        ORDER BY growth_pct DESC
        LIMIT 10
    """).fetchall()

    add("Product | Department | Category | 2012 Revenue | 2015 Revenue | Growth %")
    add("-" * 110)

    for r in growing:
        add(
            f"{r[0]} | {r[1]} | {r[2]} | "
            f"{fmt(r[3])} | {fmt(r[4])} | {fmt(r[5])}%"
        )

    # --------------------------------------------------------
    # 7. TOP 10 DECLINING PRODUCTS
    # --------------------------------------------------------

    section("TOP 10 DECLINING PRODUCTS BY REVENUE")

    declining = con.execute("""
        WITH product_yearly AS (
            SELECT
                item_id,
                dept_id,
                cat_id,
                year,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY item_id, dept_id, cat_id, year
        ),
        product_pivot AS (
            SELECT
                item_id,
                dept_id,
                cat_id,
                SUM(CASE WHEN year = 2012 THEN revenue ELSE 0 END) AS revenue_2012,
                SUM(CASE WHEN year = 2015 THEN revenue ELSE 0 END) AS revenue_2015
            FROM product_yearly
            GROUP BY item_id, dept_id, cat_id
        )
        SELECT
            item_id,
            dept_id,
            cat_id,
            revenue_2012,
            revenue_2015,
            ROUND(
                100.0 * (revenue_2015 - revenue_2012) /
                NULLIF(revenue_2012, 0), 2
            ) AS growth_pct
        FROM product_pivot
        WHERE revenue_2012 >= 100
          AND revenue_2015 < revenue_2012
        ORDER BY growth_pct ASC
        LIMIT 10
    """).fetchall()

    add("Product | Department | Category | 2012 Revenue | 2015 Revenue | Growth %")
    add("-" * 110)

    for r in declining:
        add(
            f"{r[0]} | {r[1]} | {r[2]} | "
            f"{fmt(r[3])} | {fmt(r[4])} | {fmt(r[5])}%"
        )

    # --------------------------------------------------------
    # 8. PRODUCT REVENUE GROWTH CLASSIFICATION
    # --------------------------------------------------------

    section("PRODUCT REVENUE GROWTH CLASSIFICATION")

    classification = con.execute("""
        WITH product_yearly AS (
            SELECT
                item_id,
                year,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY item_id, year
        ),
        product_pivot AS (
            SELECT
                item_id,
                SUM(CASE WHEN year = 2012 THEN revenue ELSE 0 END) AS revenue_2012,
                SUM(CASE WHEN year = 2015 THEN revenue ELSE 0 END) AS revenue_2015
            FROM product_yearly
            GROUP BY item_id
        ),
        classified AS (
            SELECT
                item_id,
                revenue_2012,
                revenue_2015,
                CASE
                    WHEN revenue_2015 > revenue_2012 * 1.10
                        THEN 'Growing'
                    WHEN revenue_2015 < revenue_2012 * 0.90
                        THEN 'Declining'
                    ELSE 'Stable'
                END AS trend
            FROM product_pivot
        )
        SELECT
            trend,
            COUNT(*) AS products,
            SUM(revenue_2012) AS revenue_2012,
            SUM(revenue_2015) AS revenue_2015,
            ROUND(
                100.0 * (
                    SUM(revenue_2015) - SUM(revenue_2012)
                ) / NULLIF(SUM(revenue_2012), 0), 2
            ) AS combined_growth_pct
        FROM classified
        GROUP BY trend
        ORDER BY products DESC
    """).fetchall()

    add("Trend | Products | 2012 Revenue | 2015 Revenue | Combined Growth %")
    add("-" * 110)

    for r in classification:
        add(
            f"{r[0]} | {r[1]:,} | {fmt(r[2])} | "
            f"{fmt(r[3])} | {fmt(r[4])}%"
        )

    # --------------------------------------------------------
    # 9. REVENUE CONCENTRATION
    # --------------------------------------------------------

    section("TOP PRODUCT REVENUE CONCENTRATION")

    concentration = con.execute("""
        WITH product_revenue AS (
            SELECT
                item_id,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY item_id
        ),
        ranked AS (
            SELECT
                item_id,
                revenue,
                ROW_NUMBER() OVER (ORDER BY revenue DESC) AS revenue_rank
            FROM product_revenue
        )
        SELECT
            COUNT(*) FILTER (WHERE revenue_rank <= 5) AS top_5_products,
            SUM(revenue) FILTER (WHERE revenue_rank <= 5) AS top_5_revenue,
            COUNT(*) FILTER (WHERE revenue_rank <= 10) AS top_10_products,
            SUM(revenue) FILTER (WHERE revenue_rank <= 10) AS top_10_revenue,
            SUM(revenue) AS total_revenue
        FROM ranked
    """).fetchone()

    top_5_share = 100 * concentration[1] / concentration[4]
    top_10_share = 100 * concentration[3] / concentration[4]

    add(f"Total products: {overall[3]:,}")
    add(f"Top 5 product revenue: {fmt(concentration[1])}")
    add(f"Top 5 revenue share: {fmt(top_5_share)}%")
    add(f"Top 10 product revenue: {fmt(concentration[3])}")
    add(f"Top 10 revenue share: {fmt(top_10_share)}%")

    # --------------------------------------------------------
    # 10. FINAL VALIDATION
    # --------------------------------------------------------

    section("FINAL REVENUE GROWTH VALIDATION")

    checks = [
        ("Record count matches", total_records == 44545890),
        ("Total units match", total_units == 52088177),
        ("Total revenue matches previous analysis",
         abs(total_revenue - 148850943.95) < 0.02),
        ("Products equal 3,049", overall[3] == 3049),
        ("Stores equal 10", overall[4] == 10),
        ("Selling days equal 1,461", overall[5] == 1461),
        ("Positive sales without price equals zero", overall[6] == 0),
        ("Four complete years available", len(yearly) == 4),
        ("Product growth classification covers all products",
         sum(r[1] for r in classification) == 3049),
    ]

    for name, passed in checks:
        add(f"{name}: {'PASS' if passed else 'FAIL'}")

    if not all(passed for _, passed in checks):
        raise ValueError("Revenue growth validation failed.")

    # --------------------------------------------------------
    # 11. METHODOLOGY AND BUSINESS NOTES
    # --------------------------------------------------------

    section("METHODOLOGY AND BUSINESS NOTES")

    notes = [
        "Analysis covers complete calendar years 2012 through 2015.",
        "Estimated revenue = units sold multiplied by available weekly sell price.",
        "Missing prices remain NULL and are not replaced with zero.",
        "Revenue growth compares 2015 against 2012.",
        "CAGR represents annualized growth over three year-to-year intervals.",
        "Product growth ranking requires at least 100 revenue units in 2012.",
        "Product trend classification uses endpoint revenue changes.",
        "Growing means more than 10% growth; declining means more than 10% decline.",
        "Stable means the endpoint change is between -10% and +10%, inclusive.",
        "Revenue concentration measures the share generated by top-ranked products.",
        "Growth percentages are descriptive and do not establish causes.",
        "Revenue is estimated sales value, not audited accounting revenue.",
        "Actual profit and profit margin cannot be calculated without product costs.",
        "Business opportunities are analytical signals, not guaranteed outcomes.",
    ]

    for note in notes:
        add(f"- {note}")

    add()
    add("=" * 110)
    add("REVENUE GROWTH AND BUSINESS OPPORTUNITY ANALYSIS COMPLETED")
    add("=" * 110)

    REPORT_FILE.write_text("\n".join(report), encoding="utf-8")
    print(f"\nReport saved: {REPORT_FILE}")

finally:
    con.close()
