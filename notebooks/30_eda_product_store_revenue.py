
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# PRODUCT-STORE REVENUE PERFORMANCE AND OPPORTUNITY ANALYSIS
# Complete years: 2012-2015
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "processed" / "sales_price_integrated"
REPORT_DIR = BASE_DIR / "reports"
TEMP_DIR = BASE_DIR / "temp" / "duckdb"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

REPORT_FILE = REPORT_DIR / "product_store_revenue_analysis.txt"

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

def add(value=""):
    print(value)
    report.append(str(value))

def section(title):
    add()
    add("=" * 115)
    add(title)
    add("=" * 115)

def fmt(value, decimals=2):
    if value is None:
        return "N/A"
    return f"{value:,.{decimals}f}"

try:
    add("=" * 115)
    add("STOCKPILOT AI - PRODUCT-STORE REVENUE PERFORMANCE AND OPPORTUNITY ANALYSIS")
    add("=" * 115)

    # --------------------------------------------------------
    # 1. OVERALL SUMMARY
    # --------------------------------------------------------

    section("OVERALL DATA SUMMARY")

    overall = con.execute("""
        SELECT
            COUNT(*) AS records,
            SUM(units_sold) AS units,
            SUM(estimated_revenue) AS revenue,
            COUNT(DISTINCT item_id) AS products,
            COUNT(DISTINCT store_id) AS stores,
            COUNT(DISTINCT date) AS selling_days,
            COUNT(DISTINCT (item_id, store_id)) AS product_store_combinations,
            COUNT(*) FILTER (
                WHERE sell_price IS NULL AND units_sold > 0
            ) AS positive_sales_without_price
        FROM revenue_data
    """).fetchone()

    for label, value in [
        ("Total records", f"{overall[0]:,}"),
        ("Total units sold", f"{overall[1]:,}"),
        ("Estimated revenue", fmt(overall[2])),
        ("Unique products", f"{overall[3]:,}"),
        ("Unique stores", f"{overall[4]:,}"),
        ("Selling days", f"{overall[5]:,}"),
        ("Product-store combinations", f"{overall[6]:,}"),
        ("Positive sales without price", f"{overall[7]:,}")
    ]:
        add(f"{label:<40}: {value}")

    # --------------------------------------------------------
    # 2. PRODUCT-STORE AGGREGATION
    # --------------------------------------------------------

    con.execute("""
        CREATE OR REPLACE TEMP TABLE product_store_summary AS
        SELECT
            item_id,
            dept_id,
            cat_id,
            store_id,
            state_id,
            SUM(units_sold) AS total_units,
            SUM(estimated_revenue) AS total_revenue,
            COUNT(DISTINCT date) AS selling_days,
            COUNT(*) FILTER (
                WHERE units_sold > 0
            ) AS positive_sales_days,
            SUM(estimated_revenue) /
            NULLIF(SUM(
                CASE WHEN sell_price IS NOT NULL
                THEN units_sold ELSE 0 END
            ), 0) AS weighted_average_price
        FROM revenue_data
        GROUP BY
            item_id, dept_id, cat_id, store_id, state_id
    """)

    # --------------------------------------------------------
    # 3. TOP 5 PRODUCTS BY REVENUE IN EACH STORE
    # --------------------------------------------------------

    section("TOP 5 PRODUCTS BY REVENUE IN EACH STORE")

    top_products = con.execute("""
        WITH ranked AS (
            SELECT
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY store_id
                    ORDER BY total_revenue DESC, item_id
                ) AS store_rank
            FROM product_store_summary
        )
        SELECT
            store_id,
            item_id,
            dept_id,
            cat_id,
            total_units,
            total_revenue,
            weighted_average_price,
            store_rank
        FROM ranked
        WHERE store_rank <= 5
        ORDER BY store_id, store_rank
    """).fetchall()

    current_store = None

    for r in top_products:
        if current_store != r[0]:
            current_store = r[0]
            add()
            add(f"STORE: {current_store}")
            add("-" * 100)
            add("Rank | Product | Department | Units | Revenue | Weighted Average Price")

        add(
            f"{r[7]} | {r[1]} | {r[2]} | {r[4]:,} | "
            f"{fmt(r[5])} | {fmt(r[6], 4)}"
        )

    # --------------------------------------------------------
    # 4. LOWEST POSITIVE-REVENUE PRODUCTS BY STORE
    # --------------------------------------------------------

    section("BOTTOM 5 POSITIVE-REVENUE PRODUCTS IN EACH STORE")

    add("Zero-revenue products are excluded from this ranking.")

    bottom_products = con.execute("""
        WITH ranked AS (
            SELECT
                *,
                ROW_NUMBER() OVER (
                    PARTITION BY store_id
                    ORDER BY total_revenue ASC, item_id
                ) AS store_rank
            FROM product_store_summary
            WHERE total_revenue > 0
        )
        SELECT
            store_id,
            item_id,
            dept_id,
            total_units,
            total_revenue,
            store_rank
        FROM ranked
        WHERE store_rank <= 5
        ORDER BY store_id, store_rank
    """).fetchall()

    current_store = None

    for r in bottom_products:
        if current_store != r[0]:
            current_store = r[0]
            add()
            add(f"STORE: {current_store}")
            add("-" * 100)
            add("Rank | Product | Department | Units | Revenue")

        add(
            f"{r[5]} | {r[1]} | {r[2]} | "
            f"{r[3]:,} | {fmt(r[4])}"
        )

    # --------------------------------------------------------
    # 5. TOP 10 PRODUCT-STORE COMBINATIONS
    # --------------------------------------------------------

    section("TOP 10 PRODUCT-STORE COMBINATIONS BY REVENUE")

    top_combinations = con.execute("""
        SELECT
            item_id,
            store_id,
            state_id,
            dept_id,
            total_units,
            total_revenue,
            weighted_average_price,
            positive_sales_days
        FROM product_store_summary
        ORDER BY total_revenue DESC
        LIMIT 10
    """).fetchall()

    add("Product | Store | State | Department | Units | Revenue | Avg Price | Positive Days")
    add("-" * 115)

    for r in top_combinations:
        add(
            f"{r[0]} | {r[1]} | {r[2]} | {r[3]} | "
            f"{r[4]:,} | {fmt(r[5])} | {fmt(r[6], 4)} | {r[7]}"
        )

    # --------------------------------------------------------
    # 6. LOWEST POSITIVE-REVENUE PRODUCT-STORE COMBINATIONS
    # --------------------------------------------------------

    section("BOTTOM 10 POSITIVE-REVENUE PRODUCT-STORE COMBINATIONS")

    bottom_combinations = con.execute("""
        SELECT
            item_id,
            store_id,
            state_id,
            dept_id,
            total_units,
            total_revenue
        FROM product_store_summary
        WHERE total_revenue > 0
        ORDER BY total_revenue ASC
        LIMIT 10
    """).fetchall()

    add("Product | Store | State | Department | Units | Revenue")
    add("-" * 115)

    for r in bottom_combinations:
        add(
            f"{r[0]} | {r[1]} | {r[2]} | {r[3]} | "
            f"{r[4]:,} | {fmt(r[5])}"
        )

    # --------------------------------------------------------
    # 7. STORE CATEGORY REVENUE CONTRIBUTION
    # --------------------------------------------------------

    section("CATEGORY REVENUE CONTRIBUTION BY STORE")

    category_store = con.execute("""
        WITH store_category AS (
            SELECT
                store_id,
                cat_id,
                SUM(units_sold) AS units,
                SUM(estimated_revenue) AS revenue
            FROM revenue_data
            GROUP BY store_id, cat_id
        ),
        shares AS (
            SELECT
                store_id,
                cat_id,
                units,
                revenue,
                ROUND(
                    100.0 * revenue /
                    NULLIF(
                        SUM(revenue) OVER (PARTITION BY store_id), 0
                    ), 2
                ) AS store_revenue_share
            FROM store_category
        )
        SELECT
            store_id,
            cat_id,
            units,
            revenue,
            store_revenue_share
        FROM shares
        ORDER BY store_id, revenue DESC
    """).fetchall()

    add("Store | Category | Units | Revenue | Store Revenue Share")
    add("-" * 115)

    for r in category_store:
        add(
            f"{r[0]} | {r[1]} | {r[2]:,} | "
            f"{fmt(r[3])} | {r[4]}%"
        )

    # --------------------------------------------------------
    # 8. PRODUCT PERFORMANCE ACROSS STORES
    # --------------------------------------------------------

    section("PRODUCT PERFORMANCE ACROSS STORES")

    product_store_variation = con.execute("""
        WITH product_summary AS (
            SELECT
                item_id,
                cat_id,
                COUNT(*) AS store_count,
                MIN(total_revenue) AS minimum_store_revenue,
                MAX(total_revenue) AS maximum_store_revenue,
                AVG(total_revenue) AS average_store_revenue,
                STDDEV_POP(total_revenue) AS revenue_stddev
            FROM product_store_summary
            GROUP BY item_id, cat_id
        )
        SELECT
            item_id,
            cat_id,
            store_count,
            minimum_store_revenue,
            maximum_store_revenue,
            average_store_revenue,
            revenue_stddev
        FROM product_summary
        ORDER BY revenue_stddev DESC
        LIMIT 10
    """).fetchall()

    add("Product | Category | Stores | Min Store Revenue | Max Store Revenue | Avg | Std Dev")
    add("-" * 115)

    for r in product_store_variation:
        add(
            f"{r[0]} | {r[1]} | {r[2]} | "
            f"{fmt(r[3])} | {fmt(r[4])} | "
            f"{fmt(r[5])} | {fmt(r[6])}"
        )

    # --------------------------------------------------------
    # 9. STORE REVENUE CONTRIBUTION
    # --------------------------------------------------------

    section("STORE REVENUE CONTRIBUTION")

    store_summary = con.execute("""
        SELECT
            store_id,
            state_id,
            SUM(total_units) AS units,
            SUM(total_revenue) AS revenue,
            ROUND(
                100.0 * SUM(total_revenue) /
                NULLIF(SUM(SUM(total_revenue)) OVER(), 0), 2
            ) AS revenue_share,
            COUNT(*) AS product_count
        FROM product_store_summary
        GROUP BY store_id, state_id
        ORDER BY revenue DESC
    """).fetchall()

    add("Store | State | Units | Revenue | Revenue Share | Products")
    add("-" * 115)

    for r in store_summary:
        add(
            f"{r[0]} | {r[1]} | {r[2]:,} | "
            f"{fmt(r[3])} | {r[4]}% | {r[5]:,}"
        )

    # --------------------------------------------------------
    # 10. PRODUCT-STORE PERFORMANCE CLASSIFICATION
    # --------------------------------------------------------

    section("PRODUCT-STORE REVENUE PERFORMANCE CLASSIFICATION")

    classification = con.execute("""
        WITH product_store_ranked AS (
            SELECT
                *,
                AVG(total_revenue) OVER (
                    PARTITION BY store_id
                ) AS store_average_revenue
            FROM product_store_summary
        ),
        classified AS (
            SELECT
                *,
                CASE
                    WHEN total_revenue > store_average_revenue * 1.10
                        THEN 'Above Store Average'
                    WHEN total_revenue < store_average_revenue * 0.90
                        THEN 'Below Store Average'
                    ELSE 'Near Store Average'
                END AS performance
            FROM product_store_ranked
        )
        SELECT
            performance,
            COUNT(*) AS combinations,
            SUM(total_units) AS units,
            SUM(total_revenue) AS revenue
        FROM classified
        GROUP BY performance
        ORDER BY combinations DESC
    """).fetchall()

    add("Performance | Combinations | Units | Revenue")
    add("-" * 115)

    for r in classification:
        add(
            f"{r[0]} | {r[1]:,} | {r[2]:,} | {fmt(r[3])}"
        )

    # --------------------------------------------------------
    # 11. VALIDATION
    # --------------------------------------------------------

    section("FINAL PRODUCT-STORE REVENUE VALIDATION")

    validation = con.execute("""
        SELECT
            COUNT(*) AS combinations,
            SUM(total_units) AS units,
            SUM(total_revenue) AS revenue,
            COUNT(*) FILTER (
                WHERE selling_days <> 1461
            ) AS incorrect_selling_day_combinations,
            COUNT(*) FILTER (
                WHERE total_units < 0 OR total_revenue < 0
            ) AS negative_combinations
        FROM product_store_summary
    """).fetchone()

    checks = [
        ("Product-store combinations equal 30,490", validation[0] == 30490),
        ("Total units match previous analysis", validation[1] == 52088177),
        (
            "Revenue matches previous analysis",
            abs(validation[2] - 148850943.95) < 0.02
        ),
        ("All combinations have 1,461 observations",
         validation[3] == 0),
        ("No negative product-store totals", validation[4] == 0),
        ("Product count equals 3,049", overall[3] == 3049),
        ("Store count equals 10", overall[4] == 10),
        ("Positive sales without price equals zero", overall[7] == 0),
        ("Top 5 rankings cover all 10 stores",
         len(top_products) == 50),
        ("Bottom 5 rankings cover all 10 stores",
         len(bottom_products) == 50),
    ]

    for name, passed in checks:
        add(f"{name}: {'PASS' if passed else 'FAIL'}")

    if not all(passed for _, passed in checks):
        raise ValueError("Product-store revenue validation failed.")

    # --------------------------------------------------------
    # 12. METHODOLOGY
    # --------------------------------------------------------

    section("METHODOLOGY AND BUSINESS NOTES")

    notes = [
        "Analysis uses complete calendar years 2012-2015.",
        "One product-store combination represents one item in one store.",
        "Revenue is calculated as units sold multiplied by available weekly price.",
        "Missing prices are retained as NULL.",
        "Product rankings are based on total estimated revenue.",
        "Bottom rankings exclude zero-revenue combinations.",
        "Store category share is calculated within each individual store.",
        "Product-store variation is descriptive and does not prove causation.",
        "Above and below store average use exploratory 10% thresholds.",
        "High revenue variation may reflect store scale and demand differences.",
        "M5 does not provide actual inventory or stockout information.",
        "Revenue is not profit; actual costs are unavailable.",
        "Business opportunities require further operational validation."
    ]

    for note in notes:
        add(f"- {note}")

    add()
    add("=" * 115)
    add("PRODUCT-STORE REVENUE ANALYSIS COMPLETED")
    add("=" * 115)

    REPORT_FILE.write_text("\n".join(report), encoding="utf-8")

    print(f"\nReport saved: {REPORT_FILE}")

finally:
    con.close()
