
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
    # DAILY SALES AGGREGATION
    # ==========================================

    con.execute("""
        CREATE OR REPLACE TEMP VIEW daily_sales AS
        SELECT
            date,
            EXTRACT(YEAR FROM date)::INTEGER AS sales_year,
            EXTRACT(QUARTER FROM date)::INTEGER AS quarter_number,
            EXTRACT(MONTH FROM date)::INTEGER AS month_number,
            SUM(units_sold) AS total_units
        FROM integrated_sales
        GROUP BY date
    """)

    # ==========================================
    # YEARLY PERFORMANCE
    # ==========================================

    yearly_results = con.execute("""
        SELECT
            sales_year,
            SUM(total_units) AS total_units,
            COUNT(*) AS selling_days,
            ROUND(AVG(total_units), 2) AS avg_daily_units
        FROM daily_sales
        GROUP BY sales_year
        ORDER BY sales_year
    """).fetchall()

    # ==========================================
    # YEAR-OVER-YEAR GROWTH
    # ==========================================

    yearly_growth = con.execute("""
        WITH yearly AS (
            SELECT
                sales_year,
                SUM(total_units) AS total_units
            FROM daily_sales
            GROUP BY sales_year
        )
        SELECT
            sales_year,
            total_units,
            LAG(total_units) OVER (
                ORDER BY sales_year
            ) AS previous_year_units,
            ROUND(
                (total_units - LAG(total_units) OVER (
                    ORDER BY sales_year
                )) * 100.0 /
                NULLIF(LAG(total_units) OVER (
                    ORDER BY sales_year
                ), 0),
                2
            ) AS growth_pct
        FROM yearly
        ORDER BY sales_year
    """).fetchall()

    # ==========================================
    # QUARTERLY PERFORMANCE
    # ==========================================

    quarterly_results = con.execute("""
        SELECT
            sales_year,
            quarter_number,
            SUM(total_units) AS total_units,
            COUNT(*) AS selling_days,
            ROUND(AVG(total_units), 2) AS avg_daily_units
        FROM daily_sales
        GROUP BY sales_year, quarter_number
        ORDER BY sales_year, quarter_number
    """).fetchall()

    # ==========================================
    # OVERALL QUARTERLY SEASONALITY
    # ==========================================

    seasonal_results = con.execute("""
        SELECT
            quarter_number,
            SUM(total_units) AS total_units,
            COUNT(*) AS selling_days,
            ROUND(AVG(total_units), 2) AS avg_daily_units
        FROM daily_sales
        GROUP BY quarter_number
        ORDER BY quarter_number
    """).fetchall()

    # ==========================================
    # HIGHEST AND LOWEST DEMAND DAYS
    # ==========================================

    highest_day = con.execute("""
        SELECT date, total_units
        FROM daily_sales
        ORDER BY total_units DESC, date
        LIMIT 1
    """).fetchone()

    lowest_day = con.execute("""
        SELECT date, total_units
        FROM daily_sales
        ORDER BY total_units ASC, date
        LIMIT 1
    """).fetchone()

    # ==========================================
    # MONTHLY SEASONALITY
    # ==========================================

    monthly_results = con.execute("""
        SELECT
            month_number,
            STRFTIME(MAKE_DATE(2000, month_number, 1), '%B')
                AS month_name,
            SUM(total_units) AS total_units,
            COUNT(*) AS selling_days,
            ROUND(AVG(total_units), 2) AS avg_daily_units
        FROM daily_sales
        GROUP BY month_number
        ORDER BY month_number
    """).fetchall()

    # ==========================================
    # REPORT GENERATION
    # ==========================================

    lines = []

    lines.append("=" * 95)
    lines.append("STOCKPILOT AI - SEASONAL DEMAND ANALYSIS")
    lines.append("=" * 95)

    # Yearly results
    lines.append("\n--- YEARLY SALES PERFORMANCE ---")
    lines.append(
        f"{'Year':<10} {'Total Units':>18} "
        f"{'Selling Days':>14} {'Avg Daily Units':>18}"
    )

    for row in yearly_results:
        year, units, days, avg_daily = row

        lines.append(
            f"{year:<10} {units:>18,} "
            f"{days:>14,} {avg_daily:>18,.2f}"
        )

    # Growth results
    lines.append("\n--- YEAR-OVER-YEAR GROWTH ---")
    lines.append(
        f"{'Year':<10} {'Current Units':>18} "
        f"{'Previous Units':>18} {'Growth %':>12}"
    )

    for row in yearly_growth:
        year, current, previous, growth = row

        previous_text = (
            f"{previous:,}" if previous is not None else "N/A"
        )

        growth_text = (
            f"{growth:.2f}%" if growth is not None else "N/A"
        )

        lines.append(
            f"{year:<10} {current:>18,} "
            f"{previous_text:>18} {growth_text:>12}"
        )

    # Quarterly results
    lines.append("\n--- YEAR-WISE QUARTERLY PERFORMANCE ---")
    lines.append(
        f"{'Year':<10} {'Quarter':<12} {'Total Units':>18} "
        f"{'Selling Days':>14} {'Avg Daily':>15}"
    )

    for row in quarterly_results:
        year, quarter, units, days, avg_daily = row

        lines.append(
            f"{year:<10} {'Q' + str(quarter):<12} "
            f"{units:>18,} {days:>14,} {avg_daily:>15,.2f}"
        )

    # Overall seasonal performance
    lines.append("\n--- OVERALL QUARTERLY SEASONALITY ---")
    lines.append(
        f"{'Quarter':<12} {'Total Units':>18} "
        f"{'Selling Days':>14} {'Avg Daily Units':>18}"
    )

    for row in seasonal_results:
        quarter, units, days, avg_daily = row

        lines.append(
            f"{'Q' + str(quarter):<12} {units:>18,} "
            f"{days:>14,} {avg_daily:>18,.2f}"
        )

    # Monthly performance
    lines.append("\n--- MONTHLY SEASONALITY ---")
    lines.append(
        f"{'Month':<15} {'Total Units':>18} "
        f"{'Selling Days':>14} {'Avg Daily Units':>18}"
    )

    for row in monthly_results:
        month, name, units, days, avg_daily = row

        lines.append(
            f"{name:<15} {units:>18,} "
            f"{days:>14,} {avg_daily:>18,.2f}"
        )

    # Key findings
    highest_quarter = max(seasonal_results, key=lambda x: x[3])
    lowest_quarter = min(seasonal_results, key=lambda x: x[3])

    highest_month = max(monthly_results, key=lambda x: x[4])
    lowest_month = min(monthly_results, key=lambda x: x[4])

    lines.append("\n--- KEY FINDINGS ---")

    lines.append(
        f"Highest average-demand quarter : Q{highest_quarter[0]}"
    )
    lines.append(
        f"Average daily units             : {highest_quarter[3]:,.2f}"
    )

    lines.append(
        f"Lowest average-demand quarter  : Q{lowest_quarter[0]}"
    )
    lines.append(
        f"Average daily units             : {lowest_quarter[3]:,.2f}"
    )

    lines.append(
        f"Highest average-demand month   : {highest_month[1]}"
    )
    lines.append(
        f"Average daily units             : {highest_month[4]:,.2f}"
    )

    lines.append(
        f"Lowest average-demand month    : {lowest_month[1]}"
    )
    lines.append(
        f"Average daily units             : {lowest_month[4]:,.2f}"
    )

    lines.append(
        f"\nHighest demand day              : {highest_day[0]}"
    )
    lines.append(
        f"Units sold                      : {highest_day[1]:,}"
    )

    lines.append(
        f"Lowest demand day               : {lowest_day[0]}"
    )
    lines.append(
        f"Units sold                      : {lowest_day[1]:,}"
    )

    lines.append("\n" + "=" * 95)
    lines.append("SEASONAL DEMAND ANALYSIS COMPLETED")
    lines.append("=" * 95)

    report = "\n".join(lines)

    print(report)

    report_path = REPORT_DIR / "seasonal_demand_analysis.txt"

    report_path.write_text(report, encoding="utf-8")

    print(f"\nReport saved: {report_path}")

finally:
    con.close()
