
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# PRODUCT DEMAND AND REVENUE OPPORTUNITY SEGMENTATION
# Complete years: 2012-2015
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data" / "processed" / "sales_price_integrated"
REPORT_DIR = BASE_DIR / "reports"
TEMP_DIR = BASE_DIR / "temp" / "duckdb"

REPORT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

REPORT_FILE = REPORT_DIR / "product_opportunity_segmentation.txt"

YEAR_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2012, 2016)
]

for file in YEAR_FILES:
    if not file.exists():
        raise FileNotFoundError(f"Missing file: {file}")

parquet_paths = ", ".join(
    "'" + str(file).replace("\\", "/").replace("'", "''") + "'"
    for file in YEAR_FILES
)

con = duckdb.connect()
con.execute("SET memory_limit='1GB'")
con.execute("SET threads=2")
con.execute(f"SET temp_directory='{TEMP_DIR.as_posix()}'")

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
    # --------------------------------------------------------
    # 1. LOAD DATA
    # --------------------------------------------------------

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

    add("=" * 115)
    add("STOCKPILOT AI - PRODUCT DEMAND AND REVENUE OPPORTUNITY SEGMENTATION")
    add("=" * 115)

    # --------------------------------------------------------
    # 2. OVERALL SUMMARY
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
            COUNT(DISTINCT (item_id, store_id)) AS combinations,
            COUNT(*) FILTER (
                WHERE units_sold > 0
            ) AS positive_records,
            COUNT(*) FILTER (
                WHERE units_sold = 0
            ) AS zero_records,
            COUNT(*) FILTER (
                WHERE units_sold > 0 AND sell_price IS NULL
            ) AS positive_sales_without_price
        FROM revenue_data
    """).fetchone()

    labels = [
        ("Total records", overall[0]),
        ("Total units sold", overall[1]),
        ("Estimated revenue", fmt(overall[2])),
        ("Unique products", overall[3]),
        ("Unique stores", overall[4]),
        ("Selling days", overall[5]),
        ("Product-store combinations", overall[6]),
        ("Positive-sales records", overall[7]),
        ("Zero-sales records", overall[8]),
        ("Positive sales without price", overall[9])
    ]

    for label, value in labels:
        add(f"{label:<40}: {value:,}" if isinstance(value, int)
            else f"{label:<40}: {value}")

    # --------------------------------------------------------
    # 3. PRODUCT-STORE DEMAND METRICS
    # --------------------------------------------------------

    section("BUILDING PRODUCT-STORE DEMAND METRICS")

    con.execute("""
        CREATE OR REPLACE TEMP TABLE opportunity_metrics AS
        WITH base AS (
            SELECT
                item_id,
                dept_id,
                cat_id,
                store_id,
                state_id,

                COUNT(*) AS observation_days,
                SUM(units_sold) AS total_units,
                SUM(estimated_revenue) AS total_revenue,

                COUNT(*) FILTER (
                    WHERE units_sold > 0
                ) AS positive_sales_days,

                COUNT(*) FILTER (
                    WHERE units_sold = 0
                ) AS zero_sales_days,

                AVG(units_sold) AS avg_daily_units,
                STDDEV_POP(units_sold) AS daily_stddev,

                AVG(units_sold) FILTER (
                    WHERE units_sold > 0
                ) AS avg_positive_demand,

                STDDEV_POP(units_sold) FILTER (
                    WHERE units_sold > 0
                ) AS positive_demand_stddev,

                SUM(estimated_revenue) /
                NULLIF(SUM(
                    CASE
                        WHEN sell_price IS NOT NULL
                        THEN units_sold
                        ELSE 0
                    END
                ), 0) AS weighted_average_price

            FROM revenue_data
            GROUP BY
                item_id, dept_id, cat_id, store_id, state_id
        )
        SELECT
            *,

            100.0 * zero_sales_days /
            NULLIF(observation_days, 0) AS zero_sales_percentage,

            observation_days::DOUBLE /
            NULLIF(positive_sales_days, 0) AS adi,

            daily_stddev /
            NULLIF(avg_daily_units, 0) AS daily_cv,

            POWER(
                positive_demand_stddev /
                NULLIF(avg_positive_demand, 0),
                2
            ) AS positive_demand_cv_squared

        FROM base
    """)

    add("Product-store demand metrics created successfully.")

    # --------------------------------------------------------
    # 4. DEMAND PATTERN CLASSIFICATION
    # --------------------------------------------------------

    section("DEMAND PATTERN CLASSIFICATION")

    con.execute("""
        CREATE OR REPLACE TEMP TABLE demand_segments AS
        SELECT
            *,

            CASE
                WHEN positive_sales_days = 0
                    THEN 'No Observed Demand'

                WHEN adi <= 1.32
                     AND positive_demand_cv_squared <= 0.49
                    THEN 'Smooth'

                WHEN adi <= 1.32
                     AND positive_demand_cv_squared > 0.49
                    THEN 'Erratic'

                WHEN adi > 1.32
                     AND positive_demand_cv_squared <= 0.49
                    THEN 'Intermittent'

                WHEN adi > 1.32
                     AND positive_demand_cv_squared > 0.49
                    THEN 'Lumpy'

                ELSE 'Unclassified'
            END AS demand_pattern

        FROM opportunity_metrics
    """)

    demand_summary = con.execute("""
        SELECT
            demand_pattern,
            COUNT(*) AS combinations,
            SUM(total_units) AS units,
            SUM(total_revenue) AS revenue,
            AVG(adi) AS avg_adi,
            AVG(positive_demand_cv_squared) AS avg_cv_squared,
            AVG(zero_sales_percentage) AS avg_zero_sales_percentage
        FROM demand_segments
        GROUP BY demand_pattern
        ORDER BY combinations DESC
    """).fetchall()

    add("Pattern | Combinations | Units | Revenue | Avg ADI | Avg CV² | Avg Zero Sales %")
    add("-" * 115)

    for r in demand_summary:
        add(
            f"{r[0]} | {r[1]:,} | {r[2]:,} | "
            f"{fmt(r[3])} | {fmt(r[4], 3)} | "
            f"{fmt(r[5], 3)} | {fmt(r[6], 2)}%"
        )

    # --------------------------------------------------------
    # 5. ABC REVENUE CLASSIFICATION
    # --------------------------------------------------------

    section("ABC REVENUE CLASSIFICATION")

    con.execute("""
        CREATE OR REPLACE TEMP TABLE abc_segments AS
        WITH ranked AS (
            SELECT
                *,
                SUM(total_revenue) OVER (
                    ORDER BY total_revenue DESC, item_id, store_id
                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                ) AS cumulative_revenue
            FROM demand_segments
        ),
        percentages AS (
            SELECT
                *,
                100.0 * cumulative_revenue /
                NULLIF(SUM(total_revenue) OVER (), 0)
                AS cumulative_revenue_percentage
            FROM ranked
        )
        SELECT
            *,
            CASE
                WHEN cumulative_revenue_percentage <= 80
                    THEN 'A'
                WHEN cumulative_revenue_percentage <= 95
                    THEN 'B'
                ELSE 'C'
            END AS abc_class
        FROM percentages
    """)

    abc_summary = con.execute("""
        SELECT
            abc_class,
            COUNT(*) AS combinations,
            SUM(total_units) AS units,
            SUM(total_revenue) AS revenue,
            100.0 * SUM(total_revenue) /
            NULLIF(SUM(SUM(total_revenue)) OVER (), 0)
            AS revenue_share
        FROM abc_segments
        GROUP BY abc_class
        ORDER BY abc_class
    """).fetchall()

    add("ABC Class | Combinations | Units | Revenue | Revenue Share")
    add("-" * 115)

    for r in abc_summary:
        add(
            f"{r[0]} | {r[1]:,} | {r[2]:,} | "
            f"{fmt(r[3])} | {fmt(r[4])}%"
        )

    # --------------------------------------------------------
    # 6. COMBINED ABC-XYZ STYLE SEGMENTATION
    # --------------------------------------------------------

    section("COMBINED ABC AND DEMAND PATTERN SEGMENTATION")

    combined_summary = con.execute("""
        SELECT
            abc_class,
            demand_pattern,
            COUNT(*) AS combinations,
            SUM(total_units) AS units,
            SUM(total_revenue) AS revenue
        FROM abc_segments
        GROUP BY abc_class, demand_pattern
        ORDER BY abc_class, demand_pattern
    """).fetchall()

    add("ABC | Demand Pattern | Combinations | Units | Revenue")
    add("-" * 115)

    for r in combined_summary:
        add(
            f"{r[0]} | {r[1]} | {r[2]:,} | "
            f"{r[3]:,} | {fmt(r[4])}"
        )

    # --------------------------------------------------------
    # 7. HIGH-VALUE PRODUCT-STORE COMBINATIONS
    # --------------------------------------------------------

    section("TOP 20 HIGH-VALUE PRODUCT-STORE COMBINATIONS")

    high_value = con.execute("""
        SELECT
            item_id,
            store_id,
            cat_id,
            total_units,
            total_revenue,
            abc_class,
            demand_pattern,
            positive_sales_days,
            zero_sales_percentage,
            daily_cv
        FROM abc_segments
        ORDER BY total_revenue DESC
        LIMIT 20
    """).fetchall()

    add(
        "Product | Store | Category | Units | Revenue | ABC | "
        "Demand | Positive Days | Zero % | Daily CV"
    )
    add("-" * 115)

    for r in high_value:
        add(
            f"{r[0]} | {r[1]} | {r[2]} | {r[3]:,} | "
            f"{fmt(r[4])} | {r[5]} | {r[6]} | "
            f"{r[7]} | {fmt(r[8])}% | {fmt(r[9], 3)}"
        )

    # --------------------------------------------------------
    # 8. HIGH-VALUE AND STABLE COMBINATIONS
    # --------------------------------------------------------

    section("HIGH-REVENUE AND RELATIVELY STABLE COMBINATIONS")

    stable_high_value = con.execute("""
        SELECT
            item_id,
            store_id,
            total_units,
            total_revenue,
            demand_pattern,
            positive_sales_days,
            daily_cv
        FROM abc_segments
        WHERE abc_class = 'A'
          AND demand_pattern = 'Smooth'
        ORDER BY total_revenue DESC
        LIMIT 20
    """).fetchall()

    add("Product | Store | Units | Revenue | Pattern | Positive Days | Daily CV")
    add("-" * 115)

    for r in stable_high_value:
        add(
            f"{r[0]} | {r[1]} | {r[2]:,} | "
            f"{fmt(r[3])} | {r[4]} | {r[5]} | {fmt(r[6], 3)}"
        )

    # --------------------------------------------------------
    # 9. HIGH-REVENUE BUT VOLATILE COMBINATIONS
    # --------------------------------------------------------

    section("HIGH-REVENUE BUT VOLATILE COMBINATIONS")

    volatile_high_value = con.execute("""
        SELECT
            item_id,
            store_id,
            total_units,
            total_revenue,
            demand_pattern,
            positive_sales_days,
            zero_sales_percentage,
            daily_cv
        FROM abc_segments
        WHERE abc_class = 'A'
          AND demand_pattern IN ('Erratic', 'Lumpy')
        ORDER BY total_revenue DESC
        LIMIT 20
    """).fetchall()

    add(
        "Product | Store | Units | Revenue | Pattern | "
        "Positive Days | Zero % | Daily CV"
    )
    add("-" * 115)

    for r in volatile_high_value:
        add(
            f"{r[0]} | {r[1]} | {r[2]:,} | "
            f"{fmt(r[3])} | {r[4]} | {r[5]} | "
            f"{fmt(r[6])}% | {fmt(r[7], 3)}"
        )

    # --------------------------------------------------------
    # 10. LOW-DEMAND AND HIGH-INTERMITTENCY COMBINATIONS
    # --------------------------------------------------------

    section("LOW-REVENUE AND HIGH-INTERMITTENCY COMBINATIONS")

    low_demand = con.execute("""
        SELECT
            item_id,
            store_id,
            total_units,
            total_revenue,
            demand_pattern,
            positive_sales_days,
            zero_sales_percentage,
            adi
        FROM abc_segments
        WHERE abc_class = 'C'
          AND demand_pattern IN ('Intermittent', 'Lumpy')
        ORDER BY total_revenue ASC
        LIMIT 20
    """).fetchall()

    add(
        "Product | Store | Units | Revenue | Pattern | "
        "Positive Days | Zero % | ADI"
    )
    add("-" * 115)

    for r in low_demand:
        add(
            f"{r[0]} | {r[1]} | {r[2]:,} | "
            f"{fmt(r[3])} | {r[4]} | {r[5]} | "
            f"{fmt(r[6])}% | {fmt(r[7], 3)}"
        )

    # --------------------------------------------------------
    # 11. CATEGORY-WISE OPPORTUNITY SUMMARY
    # --------------------------------------------------------

    section("CATEGORY-WISE DEMAND AND REVENUE SUMMARY")

    category_summary = con.execute("""
        SELECT
            cat_id,
            COUNT(*) AS combinations,
            SUM(total_units) AS units,
            SUM(total_revenue) AS revenue,
            AVG(zero_sales_percentage) AS avg_zero_percentage,
            AVG(daily_cv) AS avg_daily_cv,
            COUNT(*) FILTER (
                WHERE abc_class = 'A'
            ) AS class_a_combinations,
            COUNT(*) FILTER (
                WHERE demand_pattern IN ('Intermittent', 'Lumpy')
            ) AS intermittent_or_lumpy
        FROM abc_segments
        GROUP BY cat_id
        ORDER BY revenue DESC
    """).fetchall()

    add(
        "Category | Combinations | Units | Revenue | Avg Zero % | "
        "Avg Daily CV | A Class | Intermittent/Lumpy"
    )
    add("-" * 115)

    for r in category_summary:
        add(
            f"{r[0]} | {r[1]:,} | {r[2]:,} | "
            f"{fmt(r[3])} | {fmt(r[4])}% | "
            f"{fmt(r[5], 3)} | {r[6]:,} | {r[7]:,}"
        )

    # --------------------------------------------------------
    # 12. STORE-WISE OPPORTUNITY SUMMARY
    # --------------------------------------------------------

    section("STORE-WISE PRODUCT OPPORTUNITY SUMMARY")

    store_summary = con.execute("""
        SELECT
            store_id,
            COUNT(*) AS combinations,
            SUM(total_units) AS units,
            SUM(total_revenue) AS revenue,
            COUNT(*) FILTER (
                WHERE abc_class = 'A'
            ) AS class_a_combinations,
            COUNT(*) FILTER (
                WHERE demand_pattern IN ('Erratic', 'Lumpy')
            ) AS volatile_combinations,
            AVG(zero_sales_percentage) AS avg_zero_percentage
        FROM abc_segments
        GROUP BY store_id
        ORDER BY revenue DESC
    """).fetchall()

    add(
        "Store | Combinations | Units | Revenue | A Class | "
        "Volatile | Avg Zero %"
    )
    add("-" * 115)

    for r in store_summary:
        add(
            f"{r[0]} | {r[1]:,} | {r[2]:,} | "
            f"{fmt(r[3])} | {r[4]:,} | "
            f"{r[5]:,} | {fmt(r[6])}%"
        )

    # --------------------------------------------------------
    # 13. FINAL VALIDATION
    # --------------------------------------------------------

    section("FINAL SEGMENTATION VALIDATION")

    metrics = con.execute("""
        SELECT
            COUNT(*) AS combinations,
            SUM(total_units) AS units,
            SUM(total_revenue) AS revenue,
            COUNT(*) FILTER (
                WHERE observation_days <> 1461
            ) AS invalid_day_counts,
            COUNT(*) FILTER (
                WHERE total_units < 0 OR total_revenue < 0
            ) AS negative_combinations,
            COUNT(*) FILTER (
                WHERE abc_class IS NULL
            ) AS missing_abc,
            COUNT(*) FILTER (
                WHERE demand_pattern IS NULL
            ) AS missing_demand_pattern
        FROM abc_segments
    """).fetchone()

    checks = [
        ("Product-store combinations equal 30,490",
         metrics[0] == 30490),

        ("Total units match previous analyses",
         metrics[1] == 52088177),

        ("Estimated revenue matches previous analyses",
         abs(metrics[2] - 148850943.95) < 0.02),

        ("Every combination has 1,461 observations",
         metrics[3] == 0),

        ("No negative product-store totals",
         metrics[4] == 0),

        ("Every combination has an ABC class",
         metrics[5] == 0),

        ("Every combination has a demand pattern",
         metrics[6] == 0),

        ("Product count equals 3,049",
         overall[3] == 3049),

        ("Store count equals 10",
         overall[4] == 10),

        ("Positive sales without price equals zero",
         overall[9] == 0),

        ("ABC classifications cover all combinations",
         sum(r[1] for r in abc_summary) == 30490),

        ("Demand classifications cover all combinations",
         sum(r[1] for r in demand_summary) == 30490),
    ]

    for name, passed in checks:
        add(f"{name}: {'PASS' if passed else 'FAIL'}")

    if not all(passed for _, passed in checks):
        raise ValueError("Segmentation validation failed.")

    # --------------------------------------------------------
    # 14. METHODOLOGY AND LIMITATIONS
    # --------------------------------------------------------

    section("METHODOLOGY AND BUSINESS INTERPRETATION")

    notes = [
        "Analysis uses complete calendar years 2012-2015.",
        "One observation represents one product-store-day.",
        "ADI = total observation days divided by positive-sales days.",
        "Positive-demand CV squared measures variability on positive-sales days only.",
        "Smooth, Erratic, Intermittent and Lumpy use ADI 1.32 and CV squared 0.49 thresholds.",
        "ABC classification ranks product-store combinations by estimated revenue.",
        "A class targets approximately the first 80 percent of cumulative revenue.",
        "B class targets the next 15 percent and C class the remaining revenue.",
        "ABC boundaries are assigned by cumulative rank, so groups may cross exact percentage boundaries.",
        "Daily CV includes zero-sales days and is descriptive.",
        "High revenue does not necessarily mean high profit.",
        "Intermittent or lumpy demand does not prove stockouts.",
        "M5 does not provide actual on-hand inventory or supplier lead times.",
        "No actual replenishment recommendation is made in this analysis.",
        "Segmentation is exploratory and should be evaluated before operational use."
    ]

    for note in notes:
        add(f"- {note}")

    add()
    add("=" * 115)
    add("PRODUCT OPPORTUNITY SEGMENTATION COMPLETED SUCCESSFULLY")
    add("=" * 115)

    REPORT_FILE.write_text("\n".join(report), encoding="utf-8")

    print(f"\nReport saved: {REPORT_FILE}")

finally:
    con.close()
