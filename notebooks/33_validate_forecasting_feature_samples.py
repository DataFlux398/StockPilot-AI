
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI
# FORECASTING FEATURE SAMPLE VALIDATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

FEATURE_FILE = (
    BASE_DIR / "data" / "processed" /
    "forecasting_features_v1" / "forecasting_features.parquet"
)

REPORT_DIR = BASE_DIR / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

REPORT_FILE = REPORT_DIR / "forecasting_feature_sample_validation.txt"

print("=" * 75)
print("STOCKPILOT AI - FORECASTING FEATURE SAMPLE VALIDATION")
print("=" * 75)

if not FEATURE_FILE.exists():
    raise FileNotFoundError(f"Feature dataset not found: {FEATURE_FILE}")

con = duckdb.connect()

try:
    feature_path = FEATURE_FILE.as_posix().replace("'", "''")

    con.execute(f"""
        CREATE VIEW features AS
        SELECT *
        FROM read_parquet('{feature_path}')
    """)

    # --------------------------------------------------------
    # 1. SELECT PRODUCT-STORE SAMPLE
    # --------------------------------------------------------

    print("\n========== SELECTING SAMPLE ==========")

    sample = con.execute("""
        SELECT item_id, store_id
        FROM features
        GROUP BY item_id, store_id
        HAVING COUNT(rolling_mean_28) > 100
        ORDER BY item_id, store_id
        LIMIT 1
    """).fetchone()

    if sample is None:
        raise ValueError("No suitable product-store sample found.")

    item_id, store_id = sample

    print(f"Selected product : {item_id}")
    print(f"Selected store   : {store_id}")

    # --------------------------------------------------------
    # 2. DISPLAY SAMPLE FEATURE VALUES
    # --------------------------------------------------------

    rows = con.execute("""
        SELECT
            date,
            units_sold,
            lag_1,
            lag_7,
            lag_14,
            lag_28,
            rolling_mean_7,
            rolling_mean_28,
            rolling_std_28
        FROM features
        WHERE item_id = ?
          AND store_id = ?
        ORDER BY date
        LIMIT 40
    """, [item_id, store_id]).fetchall()

    print("\n========== SAMPLE FEATURE VALUES ==========")

    print(
        f"{'DATE':12} {'SALES':>7} {'LAG1':>7} "
        f"{'LAG7':>7} {'MEAN7':>10} {'MEAN28':>10}"
    )

    for row in rows:
        date, sales, lag1, lag7, mean7, mean28 = (
            row[0], row[1], row[2], row[3], row[6], row[7]
        )

        print(
            f"{str(date):12} {sales:7} "
            f"{str(lag1):>7} {str(lag7):>7} "
            f"{str(round(mean7, 2) if mean7 is not None else None):>10} "
            f"{str(round(mean28, 2) if mean28 is not None else None):>10}"
        )

    # --------------------------------------------------------
    # 3. INDEPENDENT FEATURE CALCULATION
    # --------------------------------------------------------

    print("\n========== INDEPENDENT CALCULATION ==========")

    validation = con.execute("""
        WITH ordered_sales AS (
            SELECT
                date,
                units_sold,

                LAG(units_sold, 1) OVER w AS expected_lag_1,
                LAG(units_sold, 7) OVER w AS expected_lag_7,
                LAG(units_sold, 14) OVER w AS expected_lag_14,
                LAG(units_sold, 28) OVER w AS expected_lag_28,

                CASE
                    WHEN COUNT(units_sold) OVER (
                        w ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING
                    ) = 7
                    THEN AVG(units_sold) OVER (
                        w ROWS BETWEEN 7 PRECEDING AND 1 PRECEDING
                    )
                    ELSE NULL
                END AS expected_mean_7,

                CASE
                    WHEN COUNT(units_sold) OVER (
                        w ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING
                    ) = 28
                    THEN AVG(units_sold) OVER (
                        w ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING
                    )
                    ELSE NULL
                END AS expected_mean_28,

                CASE
                    WHEN COUNT(units_sold) OVER (
                        w ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING
                    ) = 28
                    THEN STDDEV_POP(units_sold) OVER (
                        w ROWS BETWEEN 28 PRECEDING AND 1 PRECEDING
                    )
                    ELSE NULL
                END AS expected_std_28

            FROM features
            WHERE item_id = ?
              AND store_id = ?

            WINDOW w AS (ORDER BY date)
        )

        SELECT
            COUNT(*) AS total_rows,

            COUNT(*) FILTER (
                WHERE f.lag_1 IS DISTINCT FROM e.expected_lag_1
            ) AS lag_1_errors,

            COUNT(*) FILTER (
                WHERE f.lag_7 IS DISTINCT FROM e.expected_lag_7
            ) AS lag_7_errors,

            COUNT(*) FILTER (
                WHERE f.lag_14 IS DISTINCT FROM e.expected_lag_14
            ) AS lag_14_errors,

            COUNT(*) FILTER (
                WHERE f.lag_28 IS DISTINCT FROM e.expected_lag_28
            ) AS lag_28_errors,

            COUNT(*) FILTER (
                WHERE
                    (f.rolling_mean_7 IS NULL
                     AND e.expected_mean_7 IS NOT NULL)
                    OR
                    (f.rolling_mean_7 IS NOT NULL
                     AND e.expected_mean_7 IS NULL)
                    OR
                    (f.rolling_mean_7 IS NOT NULL
                     AND e.expected_mean_7 IS NOT NULL
                     AND ABS(f.rolling_mean_7 - e.expected_mean_7) > 1e-9)
            ) AS mean_7_errors,

            COUNT(*) FILTER (
                WHERE
                    (f.rolling_mean_28 IS NULL
                     AND e.expected_mean_28 IS NOT NULL)
                    OR
                    (f.rolling_mean_28 IS NOT NULL
                     AND e.expected_mean_28 IS NULL)
                    OR
                    (f.rolling_mean_28 IS NOT NULL
                     AND e.expected_mean_28 IS NOT NULL
                     AND ABS(f.rolling_mean_28 - e.expected_mean_28) > 1e-9)
            ) AS mean_28_errors,

            COUNT(*) FILTER (
                WHERE
                    (f.rolling_std_28 IS NULL
                     AND e.expected_std_28 IS NOT NULL)
                    OR
                    (f.rolling_std_28 IS NOT NULL
                     AND e.expected_std_28 IS NULL)
                    OR
                    (f.rolling_std_28 IS NOT NULL
                     AND e.expected_std_28 IS NOT NULL
                     AND ABS(f.rolling_std_28 - e.expected_std_28) > 1e-9)
            ) AS std_28_errors

        FROM ordered_sales e
        JOIN features f
          ON f.item_id = ?
         AND f.store_id = ?
         AND f.date = e.date

    """, [item_id, store_id, item_id, store_id]).fetchone()

    names = [
        "Lag 1",
        "Lag 7",
        "Lag 14",
        "Lag 28",
        "Rolling mean 7",
        "Rolling mean 28",
        "Rolling std 28"
    ]

    errors = list(validation[1:])

    print(f"Sample rows: {validation[0]:,}")

    for name, count in zip(names, errors):
        print(
            f"{name:25}: "
            f"{'PASS' if count == 0 else 'FAIL'} "
            f"({count} mismatches)"
        )

    # --------------------------------------------------------
    # 4. SAVE VALIDATION REPORT
    # --------------------------------------------------------

    all_passed = all(count == 0 for count in errors)

    with open(REPORT_FILE, "w", encoding="utf-8") as report:
        report.write("STOCKPILOT AI - FEATURE SAMPLE VALIDATION\n")
        report.write("=" * 60 + "\n\n")
        report.write(f"Product: {item_id}\n")
        report.write(f"Store: {store_id}\n")
        report.write(f"Sample rows: {validation[0]}\n\n")

        for name, count in zip(names, errors):
            report.write(
                f"{name}: {'PASS' if count == 0 else 'FAIL'} "
                f"({count} mismatches)\n"
            )

        report.write(
            f"\nOverall result: {'PASS' if all_passed else 'FAIL'}\n"
        )

    if not all_passed:
        raise ValueError("Feature sample validation failed.")

    print("\nAll sample feature calculations are correct.")
    print(f"Validation report: {REPORT_FILE}")

finally:
    con.close()

print("\n" + "=" * 75)
print("FEATURE SAMPLE VALIDATION COMPLETED")
print("=" * 75)
