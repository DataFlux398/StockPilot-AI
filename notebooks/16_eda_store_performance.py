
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
        raise FileNotFoundError(f"Missing file: {file}")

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
    # DATASET OVERVIEW
    # ==========================================

    overview = con.execute("""
        SELECT
            SUM(units_sold),
            COUNT(DISTINCT store_id),
            COUNT(DISTINCT date)
        FROM integrated_sales
    """).fetchone()

    total_units = overview[0]
    total_stores = overview[1]
    total_days = overview[2]

    # ==========================================
    # STORE-WISE PERFORMANCE
    # ==========================================

    store_results = con.execute("""
        SELECT
            store_id,
            state_id,
            SUM(units_sold) AS total_units,
            COUNT(DISTINCT date) AS selling_days,
            ROUND(
                SUM(units_sold) * 1.0 /
                COUNT(DISTINCT date), 2
            ) AS avg_daily_units,
            ROUND(
                SUM(units_sold) * 100.0 / ?,
                2
            ) AS contribution_pct
        FROM integrated_sales
        GROUP BY store_id, state_id
        ORDER BY total_units DESC
    """, [total_units]).fetchall()

    # ==========================================
    # STATE-WISE PERFORMANCE
    # ==========================================

    state_results = con.execute("""
        SELECT
            state_id,
            COUNT(DISTINCT store_id) AS total_stores,
            SUM(units_sold) AS total_units,
            ROUND(
                SUM(units_sold) * 1.0 /
                COUNT(DISTINCT date), 2
            ) AS avg_daily_units,
            ROUND(
                SUM(units_sold) * 100.0 / ?,
                2
            ) AS contribution_pct
        FROM integrated_sales
        GROUP BY state_id
        ORDER BY total_units DESC
    """, [total_units]).fetchall()

    # ==========================================
    # TOP AND LOWEST STORE
    # ==========================================

    top_store = store_results[0]
    lowest_store = store_results[-1]

    # ==========================================
    # REPORT GENERATION
    # ==========================================

    lines = []

    lines.append("=" * 85)
    lines.append("STOCKPILOT AI - STORE PERFORMANCE ANALYSIS")
    lines.append("=" * 85)

    lines.append("\n--- DATASET OVERVIEW ---")
    lines.append(f"Total Units Sold : {total_units:,}")
    lines.append(f"Total Stores     : {total_stores}")
    lines.append(f"Total Selling Days: {total_days:,}")

    # Store report
    lines.append("\n--- STORE-WISE PERFORMANCE ---")

    lines.append(
        f"{'Store':<12} {'State':<10} {'Total Units':>15} "
        f"{'Days':>8} {'Avg Daily':>12} {'Share %':>10}"
    )

    for row in store_results:
        store, state, units, days, avg_daily, share = row

        lines.append(
            f"{store:<12} {state:<10} {units:>15,} "
            f"{days:>8,} {avg_daily:>12,.2f} {share:>10.2f}"
        )

    # State report
    lines.append("\n--- STATE-WISE PERFORMANCE ---")

    lines.append(
        f"{'State':<12} {'Stores':>10} {'Total Units':>18} "
        f"{'Avg Daily':>14} {'Share %':>10}"
    )

    for row in state_results:
        state, stores, units, avg_daily, share = row

        lines.append(
            f"{state:<12} {stores:>10} {units:>18,} "
            f"{avg_daily:>14,.2f} {share:>10.2f}"
        )

    # Key findings
    lines.append("\n--- KEY FINDINGS ---")

    lines.append(f"Top-performing store   : {top_store[0]}")
    lines.append(f"State                   : {top_store[1]}")
    lines.append(f"Total units sold        : {top_store[2]:,}")
    lines.append(f"Average daily units     : {top_store[4]:,.2f}")

    lines.append(f"\nLowest-performing store : {lowest_store[0]}")
    lines.append(f"State                   : {lowest_store[1]}")
    lines.append(f"Total units sold        : {lowest_store[2]:,}")
    lines.append(f"Average daily units     : {lowest_store[4]:,.2f}")

    lines.append("\n" + "=" * 85)
    lines.append("STORE PERFORMANCE ANALYSIS COMPLETED")
    lines.append("=" * 85)

    report = "\n".join(lines)

    print(report)

    report_path = REPORT_DIR / "store_performance_analysis.txt"

    report_path.write_text(report, encoding="utf-8")

    print(f"\nReport saved: {report_path}")

finally:
    con.close()
