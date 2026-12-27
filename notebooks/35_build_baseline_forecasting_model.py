
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI - SEASONAL NAIVE BASELINE FORECASTING
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

TRAIN_FILE = ROOT / "data/processed/forecasting_training_data_v1/train.parquet"
VALIDATION_FILE = ROOT / "data/processed/forecasting_training_data_v1/validation.parquet"
TEST_FILE = ROOT / "data/processed/forecasting_training_data_v1/test.parquet"

OUTPUT_DIR = ROOT / "data/processed/baseline_forecasts_v1"
OUTPUT_FILE = OUTPUT_DIR / "seasonal_naive_predictions.parquet"

REPORT_DIR = ROOT / "reports"
REPORT_FILE = REPORT_DIR / "baseline_forecasting_metrics.txt"

TEMP_DIR = ROOT / "temp/duckdb"

TEST_START = "2015-10-01"
BLOCK_DAYS = 28

# ============================================================
# DIRECTORY SETUP
# ============================================================

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)
TEMP_DIR.mkdir(parents=True, exist_ok=True)

print("=" * 75)
print("STOCKPILOT AI - SEASONAL NAIVE BASELINE FORECASTING")
print("=" * 75)

# ============================================================
# INPUT VALIDATION
# ============================================================

for file_path in [TRAIN_FILE, VALIDATION_FILE, TEST_FILE]:
    if not file_path.exists():
        raise FileNotFoundError(f"Required input file not found: {file_path}")

# ============================================================
# DUCKDB CONFIGURATION
# ============================================================

con = duckdb.connect()

con.execute("SET memory_limit='700MB'")
con.execute("SET threads=1")
con.execute("SET preserve_insertion_order=false")
con.execute(f"SET temp_directory='{TEMP_DIR.as_posix()}'")

print("\nDuckDB configuration:")
print("Memory limit : 700MB")
print("Threads      : 1")

# ============================================================
# LOAD HISTORICAL SALES
# ============================================================

print("\n========== LOADING HISTORICAL SALES ==========")

train_path = TRAIN_FILE.as_posix()
validation_path = VALIDATION_FILE.as_posix()
test_path = TEST_FILE.as_posix()

con.execute(f"""
CREATE VIEW historical_sales AS
SELECT
    item_id,
    store_id,
    CAST(date AS DATE) AS date,
    CAST(target_units_sold AS DOUBLE) AS actual_units
FROM read_parquet([
    '{train_path}',
    '{validation_path}',
    '{test_path}'
])
""")

test_summary = con.execute("""
SELECT
    COUNT(*) AS total_rows,
    SUM(actual_units) AS total_units,
    MIN(date) AS start_date,
    MAX(date) AS end_date
FROM historical_sales
WHERE date >= DATE '2015-10-01'
""").fetchone()

test_rows = test_summary[0]
test_units = test_summary[1]

print(f"Test rows  : {test_rows:,}")
print(f"Test units : {test_units:,.0f}")
print(f"Start date : {test_summary[2]}")
print(f"End date   : {test_summary[3]}")

# ============================================================
# BUILD TEST DATA WITH BLOCK INFORMATION
# ============================================================

print("\n========== BUILDING SEASONAL NAIVE PREDICTIONS ==========")

if OUTPUT_FILE.exists():
    OUTPUT_FILE.unlink()

con.execute(f"""
COPY (
    WITH test_data AS (
        SELECT
            item_id,
            store_id,
            date,
            actual_units,

            CAST(
                FLOOR(
                    date_diff(
                        'day',
                        DATE '{TEST_START}',
                        date
                    ) / {BLOCK_DAYS}.0
                ) AS INTEGER
            ) AS block_number,

            CAST(
                date_diff(
                    'day',
                    DATE '{TEST_START}',
                    date
                ) % {BLOCK_DAYS}
                AS INTEGER
            ) AS day_offset

        FROM historical_sales
        WHERE date >= DATE '{TEST_START}'
    ),

    block_data AS (
        SELECT
            *,
            CAST(
                DATE '{TEST_START}' +
                block_number * {BLOCK_DAYS}
                AS DATE
            ) AS block_start

        FROM test_data
    ),

    predictions AS (
        SELECT
            f.item_id,
            f.store_id,
            f.date,
            f.actual_units,
            f.block_number,
            f.block_start,

            COALESCE(h.actual_units, 0.0) AS predicted_units

        FROM block_data f

        LEFT JOIN historical_sales h
            ON f.item_id = h.item_id
            AND f.store_id = h.store_id
            AND h.date = (
                f.block_start
                - 7
                + CAST((f.day_offset % 7) AS INTEGER)
            )
    )

    SELECT
        item_id,
        store_id,
        date,
        block_number,
        block_start,
        actual_units,
        predicted_units,

        ABS(actual_units - predicted_units) AS absolute_error,

        CASE
            WHEN actual_units = 0
            THEN NULL
            ELSE ABS(actual_units - predicted_units) / actual_units
        END AS absolute_percentage_error

    FROM predictions

) TO '{OUTPUT_FILE.as_posix()}'
(FORMAT PARQUET, COMPRESSION ZSTD)
""")

print("Seasonal naive predictions generated.")

# ============================================================
# VALIDATE PREDICTIONS
# ============================================================

print("\n========== PREDICTION VALIDATION ==========")

prediction_summary = con.execute(f"""
SELECT
    COUNT(*) AS prediction_rows,
    COUNT(DISTINCT item_id) AS unique_products,
    COUNT(DISTINCT store_id) AS unique_stores,
    SUM(actual_units) AS actual_units,
    SUM(predicted_units) AS predicted_units,
    SUM(absolute_error) AS total_absolute_error,
    MIN(date) AS start_date,
    MAX(date) AS end_date,
    COUNT(*) FILTER (
        WHERE predicted_units IS NULL
    ) AS missing_predictions
FROM read_parquet('{OUTPUT_FILE.as_posix()}')
""").fetchone()

prediction_rows = prediction_summary[0]
unique_products = prediction_summary[1]
unique_stores = prediction_summary[2]
actual_units = prediction_summary[3]
predicted_units = prediction_summary[4]
total_absolute_error = prediction_summary[5]
missing_predictions = prediction_summary[8]

print(f"Prediction rows       : {prediction_rows:,}")
print(f"Unique products       : {unique_products:,}")
print(f"Unique stores         : {unique_stores:,}")
print(f"Actual units          : {actual_units:,.0f}")
print(f"Predicted units       : {predicted_units:,.0f}")
print(f"Missing predictions   : {missing_predictions:,}")

if prediction_rows != test_rows:
    raise ValueError(
        f"Row count mismatch: expected {test_rows:,}, "
        f"got {prediction_rows:,}"
    )

if missing_predictions != 0:
    raise ValueError("Missing predictions detected.")

# ============================================================
# FORECASTING METRICS
# ============================================================

print("\n========== BASELINE FORECASTING METRICS ==========")

metrics = con.execute(f"""
SELECT
    COUNT(*) AS total_predictions,

    AVG(absolute_error) AS mae,

    SQRT(
        AVG(POWER(actual_units - predicted_units, 2))
    ) AS rmse,

    SUM(absolute_error)
        / NULLIF(SUM(actual_units), 0) * 100 AS wape,

    AVG(absolute_percentage_error)
        FILTER (WHERE absolute_percentage_error IS NOT NULL)
        * 100 AS mape,

    SUM(actual_units) AS total_actual_units,

    SUM(predicted_units) AS total_predicted_units

FROM read_parquet('{OUTPUT_FILE.as_posix()}')
""").fetchone()

total_predictions = metrics[0]
mae = metrics[1]
rmse = metrics[2]
wape = metrics[3]
mape = metrics[4]
total_actual = metrics[5]
total_predicted = metrics[6]

print(f"Total predictions : {total_predictions:,}")
print(f"MAE               : {mae:.4f}")
print(f"RMSE              : {rmse:.4f}")
print(f"WAPE              : {wape:.4f}%")
print(f"MAPE              : {mape:.4f}%")
print(f"Actual units      : {total_actual:,.0f}")
print(f"Predicted units   : {total_predicted:,.0f}")

# ============================================================
# BLOCK-WISE PERFORMANCE
# ============================================================

print("\n========== BLOCK-WISE PERFORMANCE ==========")

block_metrics = con.execute(f"""
SELECT
    block_number,
    MIN(block_start) AS block_start,
    MIN(date) AS actual_start,
    MAX(date) AS actual_end,
    COUNT(*) AS rows,
    AVG(absolute_error) AS mae,
    SUM(absolute_error)
        / NULLIF(SUM(actual_units), 0) * 100 AS wape

FROM read_parquet('{OUTPUT_FILE.as_posix()}')

GROUP BY block_number
ORDER BY block_number
""").fetchall()

for row in block_metrics:
    print(
        f"Block {row[0]:>2} | "
        f"{row[2]} to {row[3]} | "
        f"Rows: {row[4]:,} | "
        f"MAE: {row[5]:.4f} | "
        f"WAPE: {row[6]:.4f}%"
    )

# ============================================================
# SAVE REPORT
# ============================================================

report = f"""
===========================================================================
STOCKPILOT AI - BASELINE FORECASTING VALIDATION REPORT
===========================================================================

MODEL
Seasonal Naive Baseline

FORECASTING STRATEGY
Weekly seasonal naive forecasting.
Each 28-day evaluation block uses actual sales from the
corresponding weekdays in the preceding 7 days.

EVALUATION DESIGN
Test start date : {TEST_START}
Block size      : {BLOCK_DAYS} days
Evaluation      : Rolling-origin, 28-day blocks

DATA SUMMARY
Test rows          : {test_rows:,}
Prediction rows    : {prediction_rows:,}
Unique products    : {unique_products:,}
Unique stores      : {unique_stores:,}
Actual units       : {actual_units:,.0f}
Predicted units    : {predicted_units:,.0f}
Missing predictions: {missing_predictions:,}

FORECASTING METRICS
MAE  : {mae:.6f}
RMSE : {rmse:.6f}
WAPE : {wape:.6f}%
MAPE : {mape:.6f}%

BLOCK-WISE PERFORMANCE
"""

for row in block_metrics:
    report += (
        f"\nBlock {row[0]} | "
        f"{row[2]} to {row[3]} | "
        f"Rows: {row[4]:,} | "
        f"MAE: {row[5]:.6f} | "
        f"WAPE: {row[6]:.6f}%"
    )

report += """

VALIDATION CHECKS
"""

checks = {
    "Prediction row count matches test data": prediction_rows == test_rows,
    "No missing predictions": missing_predictions == 0,
    "Actual units match test data": abs(actual_units - test_units) < 0.01,
    "Output file exists": OUTPUT_FILE.exists(),
    "At least one prediction generated": prediction_rows > 0,
}

for check_name, passed in checks.items():
    report += f"\n{check_name}: {'PASS' if passed else 'FAIL'}"

report += "\n\n"

all_passed = all(checks.values())

report += (
    "OVERALL STATUS: "
    + ("ALL CHECKS PASSED" if all_passed else "VALIDATION FAILED")
)

REPORT_FILE.write_text(report, encoding="utf-8")

print("\n========== VALIDATION RESULTS ==========")

for check_name, passed in checks.items():
    print(f"{check_name:<45}: {'PASS' if passed else 'FAIL'}")

print("\n========== OUTPUT FILES ==========")
print(f"Predictions : {OUTPUT_FILE}")
print(f"Report      : {REPORT_FILE}")

print("\n" + "=" * 75)
print(
    "BASELINE FORECASTING COMPLETED SUCCESSFULLY"
    if all_passed
    else "BASELINE FORECASTING VALIDATION FAILED"
)
print("=" * 75)

con.close()

if not all_passed:
    raise RuntimeError("One or more baseline validation checks failed.")
