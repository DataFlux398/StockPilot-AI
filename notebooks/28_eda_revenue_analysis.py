
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# REVENUE AND SALES VALUE ANALYSIS
# Period: Complete years 2012-2015
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "processed" / "sales_price_integrated"
REPORT_DIR = BASE_DIR / "reports"
TEMP_DIR = BASE_DIR / "temp" / "duckdb"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

REPORT_FILE = REPORT_DIR / "revenue_analysis.txt"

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

# Revenue is calculated only where an actual weekly price exists.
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

def format_number(value, decimals=2):
    if value is None:
        return "N/A"
    return f"{value:,.{decimals}f}"

try:
    add("=" * 110)
    add("STOCKPILOT AI - REVENUE AND SALES VALUE ANALYSIS")
    add("=" * 110)

    # --------------------------------------------------------
    # 1. OVERALL REVENUE SUMMARY
    # --------------------------------------------------------

    section("OVERALL REVENUE SUMMARY")

    overall = con.execute("""
        SELECT
            COUNT(*) AS total_records,
            SUM(units_sold) AS total_units,
            SUM(CASE
                WHEN sell_price IS NOT NULL
                THEN units_sold
                ELSE 0
            END) AS priced_units,
            SUM(CASE
                WHEN sell_price IS NULL
                THEN 1
                ELSE 0
            END) AS missing_price_records,
            SUM(CASE
                WHEN sell_price IS NULL AND units_sold > 0
                THEN 1
                ELSE 0
            END) AS positive_sales_without_price,
            SUM(estimated_revenue) AS total_revenue,
            AVG(sell_price) AS average_row_price,
            MIN(sell_price) AS minimum_price,
            MAX(sell_price) AS maximum_price
        FROM revenue_data
    """).fetchone()

    (
        total_records,
        total_units,
        priced_units,
        missing_price_records,
        positive_sales_without_price,
        total_revenue,
        average_row_price,
        minimum_price,
        maximum_price
    ) = overall

    priced_unit_coverage = (
        100.0 * priced_units / total_units
        if total_units else 0
    )

    summary = [
        ("Total records", f"{total_records:,}"),
        ("Total units sold", f"{total_units:,}"),
        ("Units with available price", f"{priced_units:,}"),
        ("Priced unit coverage", f"{priced_unit_coverage:.2f}%"),
        ("Missing price records", f"{missing_price_records:,}"),
        ("Positive sales without price", f"{positive_sales_without_price:,}"),
        ("Estimated revenue", format_number(total_revenue)),
        ("Average row-level sell price", format_number(average_row_price, 4)),
        ("Minimum sell price", format_number(minimum_price, 4)),
        ("Maximum sell price", format_number(maximum_price, 4))
    ]

    for label, value in summary:
        add(f"{label:<38}: {value}")

    # --------------------------------------------------------
    # 2. YEARLY REVENUE
    # --------------------------------------------------------

    section("YEARLY REVENUE PERFORMANCE")

    yearly = con.execute("""
        SELECT
            year,
            SUM(units_sold) AS total_units,
            SUM(estimated_revenue) AS revenue,
            COUNT(DISTINCT date) AS selling_days,
            ROUND(
                SUM(estimated_revenue) /
                NULLIF(SUM(
                    CASE WHEN sell_price IS NOT NULL
                    THEN units_sold ELSE 0 END
                ), 0), 4
            ) AS weighted_average_price
        FROM revenue_data
        GROUP BY year
        ORDER BY year
    """).fetchall()

    add("Year | Units Sold | Estimated Revenue | Selling Days | Weighted Average Price")
    add("-" * 110)

    for r in yearly:
        add(
            f"{r[0]} | {r[1]:,} | "
            f"{format_number(r[2])} | {r[3]} | "
            f"{format_number(r[4], 4)}"
        )

    # --------------------------------------------------------
    # 3. MONTHLY REVENUE
    # --------------------------------------------------------

    section("MONTHLY REVENUE TRENDS")

    monthly = con.execute("""
        SELECT
            EXTRACT(MONTH FROM CAST(date AS DATE)) AS month_no,
            STRFTIME(CAST(date AS DATE), '%B') AS month_name,
            SUM(units_sold) AS total_units,
            SUM(estimated_revenue) AS revenue,
            COUNT(DISTINCT date) AS selling_days
        FROM revenue_data
        GROUP BY
            EXTRACT(MONTH FROM CAST(date AS DATE)),
            STRFTIME(CAST(date AS DATE), '%B')
        ORDER BY month_no
    """).fetchall()

    add("Month | Units Sold | Estimated Revenue | Selling Days")
    add("-" * 110)

    for r in monthly:
        add(
            f"{r[1]} | {r[2]:,} | "
            f"{format_number(r[3])} | {r[4]}"
        )

    # --------------------------------------------------------
    # 4. CATEGORY REVENUE
    # --------------------------------------------------------

    section("CATEGORY-WISE REVENUE PERFORMANCE")

    category = con.execute("""
        WITH category_summary AS (
            SELECT
                cat_id,
                SUM(units_sold) AS total_units,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY cat_id
        )
        SELECT
            cat_id,
            total_units,
            revenue,
            ROUND(
                100.0 * revenue /
                NULLIF(SUM(revenue) OVER(), 0), 2
            ) AS revenue_share_pct,
            ROUND(
                revenue / NULLIF(total_units, 0), 4
            ) AS revenue_per_unit
        FROM category_summary
        ORDER BY revenue DESC
    """).fetchall()

    add("Category | Units | Revenue | Revenue Share % | Revenue per Unit")
    add("-" * 110)

    for r in category:
        add(
            f"{r[0]} | {r[1]:,} | {format_number(r[2])} | "
            f"{r[3]}% | {format_number(r[4], 4)}"
        )

    # --------------------------------------------------------
    # 5. DEPARTMENT REVENUE
    # --------------------------------------------------------

    section("DEPARTMENT-WISE REVENUE PERFORMANCE")

    department = con.execute("""
        WITH department_summary AS (
            SELECT
                dept_id,
                cat_id,
                SUM(units_sold) AS total_units,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY dept_id, cat_id
        )
        SELECT
            dept_id,
            cat_id,
            total_units,
            revenue,
            ROUND(
                100.0 * revenue /
                NULLIF(SUM(revenue) OVER(), 0), 2
            ) AS revenue_share_pct,
            ROUND(
                revenue / NULLIF(total_units, 0), 4
            ) AS revenue_per_unit
        FROM department_summary
        ORDER BY revenue DESC
    """).fetchall()

    add("Department | Category | Units | Revenue | Revenue Share % | Revenue per Unit")
    add("-" * 110)

    for r in department:
        add(
            f"{r[0]} | {r[1]} | {r[2]:,} | "
            f"{format_number(r[3])} | {r[4]}% | "
            f"{format_number(r[5], 4)}"
        )

    # --------------------------------------------------------
    # 6. STORE REVENUE
    # --------------------------------------------------------

    section("STORE-WISE REVENUE PERFORMANCE")

    stores = con.execute("""
        WITH store_summary AS (
            SELECT
                store_id,
                state_id,
                SUM(units_sold) AS total_units,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY store_id, state_id
        )
        SELECT
            store_id,
            state_id,
            total_units,
            revenue,
            ROUND(
                100.0 * revenue /
                NULLIF(SUM(revenue) OVER(), 0), 2
            ) AS revenue_share_pct,
            RANK() OVER (ORDER BY revenue DESC) AS revenue_rank
        FROM store_summary
        ORDER BY revenue DESC
    """).fetchall()

    add("Store | State | Units | Revenue | Revenue Share % | Rank")
    add("-" * 110)

    for r in stores:
        add(
            f"{r[0]} | {r[1]} | {r[2]:,} | "
            f"{format_number(r[3])} | {r[4]}% | {r[5]}"
        )

    # --------------------------------------------------------
    # 7. TOP 10 PRODUCTS BY REVENUE
    # --------------------------------------------------------

    section("TOP 10 PRODUCTS BY ESTIMATED REVENUE")

    top_products = con.execute("""
        SELECT
            item_id,
            dept_id,
            cat_id,
            SUM(units_sold) AS total_units,
            SUM(estimated_revenue) AS revenue,
            ROUND(
                SUM(estimated_revenue) /
                NULLIF(SUM(
                    CASE WHEN sell_price IS NOT NULL
                    THEN units_sold ELSE 0 END
                ), 0), 4
            ) AS weighted_average_price
        FROM revenue_data
        GROUP BY item_id, dept_id, cat_id
        ORDER BY revenue DESC
        LIMIT 10
    """).fetchall()

    add("Product | Department | Category | Units | Revenue | Weighted Avg Price")
    add("-" * 110)

    for r in top_products:
        add(
            f"{r[0]} | {r[1]} | {r[2]} | {r[3]:,} | "
            f"{format_number(r[4])} | {format_number(r[5], 4)}"
        )

    # --------------------------------------------------------
    # 8. PRODUCT-LEVEL REVENUE SUMMARY
    # --------------------------------------------------------

    section("PRODUCT REVENUE DISTRIBUTION")

    product_summary = con.execute("""
        WITH product_revenue AS (
            SELECT
                item_id,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY item_id
        )
        SELECT
            COUNT(*) AS products,
            MIN(revenue) AS minimum_revenue,
            AVG(revenue) AS average_revenue,
            MEDIAN(revenue) AS median_revenue,
            MAX(revenue) AS maximum_revenue
        FROM product_revenue
    """).fetchone()

    add(f"Unique products: {product_summary[0]:,}")
    add(f"Minimum product revenue: {format_number(product_summary[1])}")
    add(f"Average product revenue: {format_number(product_summary[2])}")
    add(f"Median product revenue: {format_number(product_summary[3])}")
    add(f"Maximum product revenue: {format_number(product_summary[4])}")

    # --------------------------------------------------------
    # 9. AVERAGE SELLING PRICE BY CATEGORY
    # --------------------------------------------------------

    section("WEIGHTED AVERAGE SELLING PRICE BY CATEGORY")

    avg_price = con.execute("""
        SELECT
            cat_id,
            SUM(estimated_revenue) /
            NULLIF(SUM(
                CASE WHEN sell_price IS NOT NULL
                THEN units_sold ELSE 0 END
            ), 0) AS weighted_average_price,
            AVG(sell_price) AS average_observation_price,
            MIN(sell_price) AS minimum_price,
            MAX(sell_price) AS maximum_price
        FROM revenue_data
        GROUP BY cat_id
        ORDER BY weighted_average_price DESC
    """).fetchall()

    add("Category | Weighted Avg Price | Average Observation Price | Min Price | Max Price")
    add("-" * 110)

    for r in avg_price:
        add(
            f"{r[0]} | {format_number(r[1], 4)} | "
            f"{format_number(r[2], 4)} | "
            f"{format_number(r[3], 4)} | "
            f"{format_number(r[4], 4)}"
        )

    # --------------------------------------------------------
    # 10. VALIDATION
    # --------------------------------------------------------

    section("FINAL REVENUE VALIDATION")

    validation = con.execute("""
        SELECT
            COUNT(*),
            SUM(units_sold),
            SUM(estimated_revenue),
            COUNT(*) FILTER (
                WHERE sell_price IS NULL AND units_sold > 0
            ),
            COUNT(*) FILTER (
                WHERE estimated_revenue < 0
            ),
            COUNT(DISTINCT item_id),
            COUNT(DISTINCT store_id),
            COUNT(DISTINCT date)
        FROM revenue_data
    """).fetchone()

    checks = [
        ("Record count matches", validation[0] == 44545890),
        ("Unit total matches", validation[1] == 52088177),
        ("Positive sales without price equals zero", validation[3] == 0),
        ("No negative estimated revenue", validation[4] == 0),
        ("Product count equals 3,049", validation[5] == 3049),
        ("Store count equals 10", validation[6] == 10),
        ("Selling days equal 1,461", validation[7] == 1461),
    ]

    for name, passed in checks:
        add(f"{name}: {'PASS' if passed else 'FAIL'}")

    if not all(passed for _, passed in checks):
        raise ValueError("Revenue validation failed.")

    # --------------------------------------------------------
    # 11. METHODOLOGY
    # --------------------------------------------------------

    section("METHODOLOGY AND BUSINESS NOTES")

    notes = [
        "Analysis uses complete calendar years 2012 through 2015.",
        "Estimated revenue = units sold multiplied by available sell price.",
        "Sell prices are weekly observations mapped to daily sales records.",
        "Missing prices remain NULL and are never replaced with zero.",
        "No positive-sales records have missing prices in the validated dataset.",
        "Weighted average price = total estimated revenue / units with price.",
        "Average observation price is a simple average of available row-level prices.",
        "Revenue share is calculated against total estimated revenue.",
        "Revenue represents estimated sales value, not audited accounting revenue.",
        "Revenue does not represent profit because costs are unavailable.",
        "Product and store rankings are based on estimated revenue.",
    ]

    for note in notes:
        add(f"- {note}")

    add()
    add("=" * 110)
    add("REVENUE AND SALES VALUE ANALYSIS COMPLETED")
    add("=" * 110)

    REPORT_FILE.write_text("\n".join(report), encoding="utf-8")

    print(f"\nReport saved: {REPORT_FILE}")

finally:
    con.close()
