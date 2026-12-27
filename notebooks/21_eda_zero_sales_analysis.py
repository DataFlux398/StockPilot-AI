
from pathlib import Path
import duckdb

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT_DIR = Path(r"D:\StockPilot-AI")

DATA_DIR = (
    PROJECT_DIR
    / "data"
    / "processed"
    / "sales_price_integrated"
)

REPORT_DIR = PROJECT_DIR / "reports"
DATABASE = PROJECT_DIR / "database" / "stockpilot.duckdb"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

YEAR_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2011, 2017)
]

SUCCESS_FILE = DATA_DIR / "_SUCCESS_ALL_YEARS"

# ==========================================
# VALIDATE DATA
# ==========================================

if not SUCCESS_FILE.exists():
    raise FileNotFoundError(
        "Integrated dataset is incomplete."
    )

for file in YEAR_FILES:
    if not file.exists():
        raise FileNotFoundError(
            f"Missing dataset: {file}"
        )

# ==========================================
# DUCKDB CONNECTION
# ==========================================

con = duckdb.connect(str(DATABASE))

con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")

try:

    # ==========================================
    # CREATE INTEGRATED SALES VIEW
    # ==========================================

    parquet_paths = ", ".join(
        "'" + str(file).replace("\\", "/").replace("'", "''") + "'"
        for file in YEAR_FILES
    )

    con.execute(f"""
        CREATE OR REPLACE VIEW integrated_sales AS
        SELECT *
        FROM read_parquet(
            [{parquet_paths}],
            union_by_name = true
        )
    """)

    # ==========================================
    # PRODUCT-LEVEL DEMAND SUMMARY
    # ==========================================

    con.execute("""
        CREATE OR REPLACE TEMP VIEW product_demand AS
        SELECT
            item_id,
            store_id,
            cat_id,
            dept_id,

            COUNT(*) AS selling_days,

            SUM(units_sold) AS total_units,

            SUM(
                CASE
                    WHEN units_sold = 0 THEN 1
                    ELSE 0
                END
            ) AS zero_sales_days,

            SUM(
                CASE
                    WHEN units_sold > 0 THEN 1
                    ELSE 0
                END
            ) AS positive_sales_days,

            ROUND(AVG(units_sold), 4) AS avg_daily_units,

            ROUND(
                STDDEV_POP(units_sold), 4
            ) AS demand_stddev,

            ROUND(
                CASE
                    WHEN AVG(units_sold) = 0 THEN NULL
                    ELSE
                        STDDEV_POP(units_sold)
                        / AVG(units_sold)
                END,
                4
            ) AS coefficient_of_variation

        FROM integrated_sales

        GROUP BY
            item_id,
            store_id,
            cat_id,
            dept_id
    """)

    # ==========================================
    # OVERALL ZERO SALES SUMMARY
    # ==========================================

    overall = con.execute("""
        SELECT
            COUNT(*) AS total_records,
            SUM(units_sold) AS total_units,

            SUM(
                CASE
                    WHEN units_sold = 0 THEN 1
                    ELSE 0
                END
            ) AS zero_sales_records,

            SUM(
                CASE
                    WHEN units_sold > 0 THEN 1
                    ELSE 0
                END
            ) AS positive_sales_records,

            COUNT(DISTINCT item_id) AS products,
            COUNT(DISTINCT store_id) AS stores,
            COUNT(DISTINCT date) AS selling_days

        FROM integrated_sales
    """).fetchone()

    total_records = overall[0]
    total_units = overall[1]
    zero_records = overall[2]
    positive_records = overall[3]
    unique_products = overall[4]
    unique_stores = overall[5]
    selling_days = overall[6]

    zero_pct = zero_records * 100.0 / total_records

    # ==========================================
    # ZERO SALES BY CATEGORY
    # ==========================================

    category_results = con.execute("""
        SELECT
            cat_id,
            COUNT(*) AS product_store_combinations,
            SUM(selling_days) AS total_observations,
            SUM(zero_sales_days) AS zero_sales_days,
            ROUND(
                SUM(zero_sales_days) * 100.0
                / SUM(selling_days),
                2
            ) AS zero_sales_pct,
            SUM(total_units) AS total_units,
            ROUND(AVG(avg_daily_units), 4) AS avg_daily_units

        FROM product_demand

        GROUP BY cat_id
        ORDER BY zero_sales_pct DESC
    """).fetchall()

    # ==========================================
    # ZERO SALES BY STORE
    # ==========================================

    store_results = con.execute("""
        SELECT
            store_id,
            COUNT(*) AS product_combinations,
            SUM(zero_sales_days) AS zero_sales_days,
            SUM(selling_days) AS total_observations,

            ROUND(
                SUM(zero_sales_days) * 100.0
                / SUM(selling_days),
                2
            ) AS zero_sales_pct,

            SUM(total_units) AS total_units

        FROM product_demand

        GROUP BY store_id
        ORDER BY zero_sales_pct DESC
    """).fetchall()

    # ==========================================
    # TOP 10 PRODUCTS BY ZERO SALES FREQUENCY
    # ==========================================

    top_zero_products = con.execute("""
        SELECT
            item_id,
            cat_id,
            store_id,
            selling_days,
            zero_sales_days,
            positive_sales_days,
            ROUND(
                zero_sales_days * 100.0 / selling_days,
                2
            ) AS zero_sales_pct,
            total_units,
            avg_daily_units

        FROM product_demand

        WHERE selling_days > 0

        ORDER BY
            zero_sales_pct DESC,
            zero_sales_days DESC

        LIMIT 10
    """).fetchall()

    # ==========================================
    # MOST CONSISTENT PRODUCTS
    # ==========================================

    consistent_products = con.execute("""
        SELECT
            item_id,
            store_id,
            total_units,
            zero_sales_days,
            positive_sales_days,
            avg_daily_units,
            coefficient_of_variation

        FROM product_demand

        WHERE
            positive_sales_days >= 30
            AND coefficient_of_variation IS NOT NULL

        ORDER BY coefficient_of_variation ASC
        LIMIT 10
    """).fetchall()

    # ==========================================
    # DEMAND INTERMITTENCY CLASSIFICATION
    # ==========================================

    # ADI = Average Demand Interval
    # CV² = Squared Coefficient of Variation
    #
    # This classification is based on standard
    # demand-pattern analysis thresholds.

    intermittency = con.execute("""
        WITH metrics AS (
            SELECT
                item_id,
                store_id,
                total_units,
                selling_days,
                zero_sales_days,
                positive_sales_days,
                avg_daily_units,
                demand_stddev,
                coefficient_of_variation,

                CASE
                    WHEN positive_sales_days = 0 THEN NULL
                    ELSE
                        selling_days * 1.0
                        / positive_sales_days
                END AS adi,

                POWER(
                    coefficient_of_variation,
                    2
                ) AS cv_squared

            FROM product_demand
        ),

        classified AS (
            SELECT
                *,

                CASE
                    WHEN positive_sales_days = 0
                        THEN 'No Demand'

                    WHEN adi <= 1.32
                         AND cv_squared <= 0.49
                        THEN 'Smooth'

                    WHEN adi > 1.32
                         AND cv_squared <= 0.49
                        THEN 'Intermittent'

                    WHEN adi <= 1.32
                         AND cv_squared > 0.49
                        THEN 'Erratic'

                    ELSE 'Lumpy'
                END AS demand_pattern

            FROM metrics
        )

        SELECT
            demand_pattern,
            COUNT(*) AS product_store_combinations,
            SUM(total_units) AS total_units,
            ROUND(AVG(adi), 4) AS avg_adi,
            ROUND(AVG(cv_squared), 4) AS avg_cv_squared,
            ROUND(
                AVG(
                    zero_sales_days * 100.0 / selling_days
                ),
                2
            ) AS avg_zero_sales_pct

        FROM classified
        GROUP BY demand_pattern

        ORDER BY product_store_combinations DESC
    """).fetchall()

    # ==========================================
    # REPORT GENERATION
    # ==========================================

    lines = []

    lines.append("=" * 100)
    lines.append(
        "STOCKPILOT AI - ZERO SALES AND DEMAND INTERMITTENCY ANALYSIS"
    )
    lines.append("=" * 100)

    # Overall
    lines.append("\n--- OVERALL SALES SUMMARY ---")

    lines.append(f"Total records               : {total_records:,}")
    lines.append(f"Total units sold            : {total_units:,}")
    lines.append(f"Zero-sales records          : {zero_records:,}")
    lines.append(f"Positive-sales records      : {positive_records:,}")
    lines.append(f"Zero-sales percentage       : {zero_pct:.2f}%")
    lines.append(f"Unique products             : {unique_products:,}")
    lines.append(f"Unique stores               : {unique_stores:,}")
    lines.append(f"Distinct selling dates      : {selling_days:,}")

    # Category
    lines.append("\n--- CATEGORY-WISE ZERO SALES ANALYSIS ---")

    lines.append(
        f"{'Category':<15} {'Combinations':>15} "
        f"{'Zero Days':>15} {'Zero Sales %':>15}"
    )

    for row in category_results:
        category, combinations, observations, zero_days, zero_pct_cat, units, avg = row

        lines.append(
            f"{category:<15} {combinations:>15,} "
            f"{zero_days:>15,} {zero_pct_cat:>14.2f}%"
        )

    # Store
    lines.append("\n--- STORE-WISE ZERO SALES ANALYSIS ---")

    lines.append(
        f"{'Store':<12} {'Combinations':>15} "
        f"{'Zero Days':>15} {'Zero Sales %':>15}"
    )

    for row in store_results:
        store, combinations, zero_days, observations, zero_pct_store, units = row

        lines.append(
            f"{store:<12} {combinations:>15,} "
            f"{zero_days:>15,} {zero_pct_store:>14.2f}%"
        )

    # Top zero-sales products
    lines.append("\n--- TOP 10 PRODUCT-STORE COMBINATIONS BY ZERO SALES ---")

    lines.append(
        f"{'Product':<22} {'Store':<10} {'Zero Days':>12} "
        f"{'Zero Sales %':>13} {'Total Units':>14}"
    )

    for row in top_zero_products:
        item, category, store, days, zero_days, positive_days, pct, units, avg = row

        lines.append(
            f"{item:<22} {store:<10} {zero_days:>12,} "
            f"{pct:>12.2f}% {units:>14,}"
        )

    # Consistent products
    lines.append("\n--- 10 MOST CONSISTENT PRODUCT-STORE COMBINATIONS ---")

    lines.append(
        f"{'Product':<22} {'Store':<10} "
        f"{'Total Units':>14} {'Zero Days':>12} "
        f"{'Avg Daily':>12} {'CV':>10}"
    )

    for row in consistent_products:
        item, store, units, zero_days, positive_days, avg, cv = row

        lines.append(
            f"{item:<22} {store:<10} {units:>14,} "
            f"{zero_days:>12,} {avg:>12.4f} {cv:>10.4f}"
        )

    # Demand classification
    lines.append("\n--- DEMAND INTERMITTENCY CLASSIFICATION ---")

    lines.append(
        f"{'Pattern':<18} {'Combinations':>16} "
        f"{'Total Units':>16} {'Avg ADI':>12} "
        f"{'Avg CV Squared':>16} {'Zero Sales %':>14}"
    )

    for row in intermittency:
        pattern, combinations, units, adi, cv2, zero_pct_pattern = row

        adi_text = f"{adi:.4f}" if adi is not None else "N/A"
        cv2_text = f"{cv2:.4f}" if cv2 is not None else "N/A"

        lines.append(
            f"{pattern:<18} {combinations:>16,} "
            f"{units:>16,} {adi_text:>12} "
            f"{cv2_text:>16} {zero_pct_pattern:>13.2f}%"
        )

    lines.append("\n--- KEY NOTES ---")

    lines.append(
        "A zero-sales day means no units were recorded for "
        "a product-store-date."
    )
    lines.append(
        "Zero sales do not necessarily mean inventory was unavailable."
    )
    lines.append(
        "ADI measures the average interval between positive-demand days."
    )
    lines.append(
        "CV squared measures relative variability in demand."
    )
    lines.append(
        "Smooth, Intermittent, Erratic and Lumpy classifications "
        "use ADI/CV squared thresholds."
    )
    lines.append(
        "The classification is exploratory and should be validated "
        "before operational use."
    )

    lines.append("\n" + "=" * 100)
    lines.append("ZERO SALES ANALYSIS COMPLETED")
    lines.append("=" * 100)

    report = "\n".join(lines)

    print(report)

    report_path = REPORT_DIR / "zero_sales_analysis.txt"

    report_path.write_text(report, encoding="utf-8")

    print(f"\nReport saved: {report_path}")

finally:
    con.close()
