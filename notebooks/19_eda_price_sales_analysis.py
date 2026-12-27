
from pathlib import Path
import duckdb

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT_DIR = Path(r"D:\StockPilot-AI")
DATA_DIR = PROJECT_DIR / "data" / "processed" / "sales_price_integrated"
REPORT_DIR = PROJECT_DIR / "reports"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

DATABASE = PROJECT_DIR / "database" / "stockpilot.duckdb"

YEAR_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2011, 2017)
]

SUCCESS_FILE = DATA_DIR / "_SUCCESS_ALL_YEARS"

# ==========================================
# VALIDATE DATA
# ==========================================

if not SUCCESS_FILE.exists():
    raise FileNotFoundError("Integrated dataset is incomplete.")

for file in YEAR_FILES:
    if not file.exists():
        raise FileNotFoundError(f"Missing dataset: {file}")

# ==========================================
# DUCKDB CONNECTION
# ==========================================

con = duckdb.connect(str(DATABASE))

con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")

try:
    parquet_paths = ", ".join(
        "'" + str(file).replace("\\", "/").replace("'", "''") + "'"
        for file in YEAR_FILES
    )

    con.execute(f"""
        CREATE OR REPLACE VIEW integrated_sales AS
        SELECT *
        FROM read_parquet([{parquet_paths}], union_by_name = true)
    """)

    # ==========================================
    # PRICE DATA COVERAGE
    # ==========================================

    coverage = con.execute("""
        SELECT
            COUNT(*) AS total_records,
            COUNT(sell_price) AS records_with_price,
            COUNT(*) - COUNT(sell_price) AS missing_prices,
            SUM(
                CASE
                    WHEN sell_price IS NULL AND units_sold > 0
                    THEN 1 ELSE 0
                END
            ) AS positive_sales_without_price
        FROM integrated_sales
    """).fetchone()

    total_records = coverage[0]
    records_with_price = coverage[1]
    missing_prices = coverage[2]
    positive_sales_without_price = coverage[3]

    coverage_pct = records_with_price * 100.0 / total_records

    # ==========================================
    # WEEKLY PRODUCT-STORE SALES
    # ==========================================

    con.execute("""
        CREATE OR REPLACE TEMP VIEW weekly_price_sales AS
        SELECT
            item_id,
            store_id,
            wm_yr_wk,
            sell_price,
            SUM(units_sold) AS weekly_units
        FROM integrated_sales
        WHERE sell_price IS NOT NULL
        GROUP BY
            item_id,
            store_id,
            wm_yr_wk,
            sell_price
    """)

    # ==========================================
    # PRICE STATISTICS
    # ==========================================

    price_stats = con.execute("""
        SELECT
            COUNT(*) AS weekly_observations,
            COUNT(DISTINCT item_id) AS products,
            COUNT(DISTINCT store_id) AS stores,
            ROUND(AVG(sell_price), 4) AS avg_price,
            ROUND(MIN(sell_price), 4) AS min_price,
            ROUND(QUANTILE_CONT(sell_price, 0.25), 4) AS q1_price,
            ROUND(MEDIAN(sell_price), 4) AS median_price,
            ROUND(QUANTILE_CONT(sell_price, 0.75), 4) AS q3_price,
            ROUND(MAX(sell_price), 4) AS max_price
        FROM weekly_price_sales
    """).fetchone()

    # ==========================================
    # PRICE RANGE ANALYSIS
    # ==========================================

    price_bands = con.execute("""
        SELECT
            CASE
                WHEN sell_price < 1 THEN 'Below 1'
                WHEN sell_price < 3 THEN '1 to 3'
                WHEN sell_price < 5 THEN '3 to 5'
                WHEN sell_price < 10 THEN '5 to 10'
                WHEN sell_price < 20 THEN '10 to 20'
                ELSE '20 and above'
            END AS price_range,

            CASE
                WHEN sell_price < 1 THEN 1
                WHEN sell_price < 3 THEN 2
                WHEN sell_price < 5 THEN 3
                WHEN sell_price < 10 THEN 4
                WHEN sell_price < 20 THEN 5
                ELSE 6
            END AS sort_order,

            COUNT(*) AS observations,
            ROUND(AVG(weekly_units), 2) AS avg_weekly_units,
            SUM(weekly_units) AS total_units

        FROM weekly_price_sales

        GROUP BY
            price_range,
            sort_order

        ORDER BY sort_order
    """).fetchall()

    # ==========================================
    # PRICE AND DEMAND CORRELATION
    # ==========================================

    correlation = con.execute("""
        SELECT
            CORR(sell_price, weekly_units),
            COUNT(*)
        FROM weekly_price_sales
    """).fetchone()

    correlation_value = correlation[0]
    correlation_observations = correlation[1]

    # ==========================================
    # CATEGORY-WISE PRICE AND DEMAND
    # ==========================================

    category_results = con.execute("""
        SELECT
            product_categories.cat_id,
            COUNT(*) AS observations,
            ROUND(AVG(weekly_price_sales.sell_price), 2) AS avg_price,
            ROUND(AVG(weekly_price_sales.weekly_units), 2)
                AS avg_weekly_units,
            CORR(
                weekly_price_sales.sell_price,
                weekly_price_sales.weekly_units
            ) AS correlation

        FROM weekly_price_sales

        JOIN (
            SELECT DISTINCT item_id, cat_id
            FROM integrated_sales
        ) AS product_categories

        ON weekly_price_sales.item_id = product_categories.item_id

        GROUP BY product_categories.cat_id
        ORDER BY avg_weekly_units DESC
    """).fetchall()

    # ==========================================
    # REPORT GENERATION
    # ==========================================

    lines = []

    lines.append("=" * 95)
    lines.append("STOCKPILOT AI - PRICE VS SALES ANALYSIS")
    lines.append("=" * 95)

    # Price coverage
    lines.append("\n--- PRICE DATA COVERAGE ---")
    lines.append(f"Total daily records              : {total_records:,}")
    lines.append(f"Records with prices              : {records_with_price:,}")
    lines.append(f"Records with missing prices      : {missing_prices:,}")
    lines.append(f"Price coverage                   : {coverage_pct:.2f}%")
    lines.append(
        f"Positive sales without price     : "
        f"{positive_sales_without_price:,}"
    )

    # Price statistics
    lines.append("\n--- PRICE DISTRIBUTION STATISTICS ---")
    lines.append(
        f"Weekly product-store observations: {price_stats[0]:,}"
    )
    lines.append(f"Unique products                  : {price_stats[1]:,}")
    lines.append(f"Unique stores                    : {price_stats[2]:,}")
    lines.append(f"Average selling price            : {price_stats[3]}")
    lines.append(f"Minimum selling price            : {price_stats[4]}")
    lines.append(f"25th percentile price            : {price_stats[5]}")
    lines.append(f"Median selling price             : {price_stats[6]}")
    lines.append(f"75th percentile price            : {price_stats[7]}")
    lines.append(f"Maximum selling price            : {price_stats[8]}")

    # Price bands
    lines.append("\n--- PRICE RANGE VS WEEKLY DEMAND ---")
    lines.append(
        f"{'Price Range':<18} {'Observations':>15} "
        f"{'Avg Weekly Units':>20} {'Total Units':>18}"
    )

    for row in price_bands:
        price_range, sort_order, observations, avg_units, units = row

        lines.append(
            f"{price_range:<18} {observations:>15,} "
            f"{avg_units:>20,.2f} {units:>18,}"
        )

    # Correlation
    lines.append("\n--- PRICE AND DEMAND CORRELATION ---")

    if correlation_value is not None:
        lines.append(
            f"Correlation coefficient : {correlation_value:.4f}"
        )
    else:
        lines.append("Correlation coefficient : Not available")

    lines.append(
        f"Weekly observations     : {correlation_observations:,}"
    )

    # Category results
    lines.append("\n--- CATEGORY-WISE PRICE AND DEMAND ---")
    lines.append(
        f"{'Category':<15} {'Observations':>15} "
        f"{'Avg Price':>12} {'Avg Weekly Units':>20} "
        f"{'Correlation':>14}"
    )

    for row in category_results:
        category, observations, avg_price, avg_units, corr = row

        corr_text = f"{corr:.4f}" if corr is not None else "N/A"

        lines.append(
            f"{category:<15} {observations:>15,} "
            f"{avg_price:>12.2f} {avg_units:>20,.2f} "
            f"{corr_text:>14}"
        )

    # Findings
    lines.append("\n--- KEY FINDINGS ---")

    if correlation_value is not None:
        if correlation_value < -0.3:
            interpretation = "Negative association"
        elif correlation_value > 0.3:
            interpretation = "Positive association"
        else:
            interpretation = "Weak linear association"

        lines.append(
            f"Overall price-demand relationship: {interpretation}"
        )

    lines.append("\nNote: Correlation does not establish causation.")
    lines.append(
        "Price bands compare product-store-week observations."
    )
    lines.append(
        "Weekly demand is aggregated from daily unit sales."
    )
    lines.append(
        "Missing prices are excluded, not replaced with zero."
    )

    lines.append("\n" + "=" * 95)
    lines.append("PRICE VS SALES ANALYSIS COMPLETED")
    lines.append("=" * 95)

    report = "\n".join(lines)

    print(report)

    report_path = REPORT_DIR / "price_sales_analysis.txt"
    report_path.write_text(report, encoding="utf-8")

    print(f"\nReport saved: {report_path}")

finally:
    con.close()
