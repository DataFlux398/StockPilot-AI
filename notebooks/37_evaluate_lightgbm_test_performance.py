
from pathlib import Path
from datetime import date, timedelta
import duckdb
import lightgbm
import joblib
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import gc

# ============================================================
# STOCKPILOT AI - FINAL LIGHTGBM TEST EVALUATION
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data/processed/forecasting_training_data_v1"
BASELINE_DIR = ROOT / "data/processed/baseline_forecasts_v1"
OUTPUT_DIR = ROOT / "data/processed/lightgbm_forecasts_v1"
MODEL_DIR = ROOT / "models"
REPORT_DIR = ROOT / "reports"
TEMP_DIR = ROOT / "temp/duckdb"

TEST_FILE = DATA_DIR / "test.parquet"
BASELINE_FILE = BASELINE_DIR / "seasonal_naive_predictions.parquet"
MODEL_FILE = MODEL_DIR / "lightgbm_demand_forecasting.pkl"

OUTPUT_FILE = OUTPUT_DIR / "lightgbm_test_predictions.parquet"
REPORT_FILE = REPORT_DIR / "lightgbm_test_evaluation.txt"

TEST_START = date(2015, 10, 1)
TEST_END = date(2016, 4, 24)
BATCH_DAYS = 28

FEATURES = [
    "lag_1",
    "lag_7",
    "lag_14",
    "lag_28",
    "rolling_mean_7",
    "rolling_mean_28",
    "rolling_std_28",
    "day_of_week",
    "day_of_month",
    "week_of_year",
    "month",
    "quarter",
    "is_weekend",
    "sell_price",
]

TARGET = "target_units_sold"

for directory in [OUTPUT_DIR, REPORT_DIR, TEMP_DIR]:
    directory.mkdir(parents=True, exist_ok=True)

print("=" * 75)
print("STOCKPILOT AI - FINAL LIGHTGBM TEST EVALUATION")
print("=" * 75)

# ============================================================
# INPUT VALIDATION
# ============================================================

for path in [TEST_FILE, BASELINE_FILE, MODEL_FILE]:
    if not path.exists():
        raise FileNotFoundError(f"Required file missing: {path}")

# ============================================================
# LOAD MODEL
# ============================================================

print("\n========== LOADING TRAINED MODEL ==========")

model = joblib.load(MODEL_FILE)

print("LightGBM model loaded.")
print(f"Best iteration: {model.best_iteration_}")

# ============================================================
# DUCKDB CONFIGURATION
# ============================================================

con = duckdb.connect()

con.execute("SET memory_limit='700MB'")
con.execute("SET threads=1")
con.execute("SET preserve_insertion_order=false")
con.execute(f"SET temp_directory='{TEMP_DIR.as_posix()}'")

test_path = TEST_FILE.as_posix()
baseline_path = BASELINE_FILE.as_posix()

# ============================================================
# TEST DATA SUMMARY
# ============================================================

print("\n========== TEST DATA SUMMARY ==========")

test_summary = con.execute(f"""
SELECT
    COUNT(*) AS rows,
    SUM(target_units_sold) AS total_units,
    MIN(date) AS start_date,
    MAX(date) AS end_date
FROM read_parquet('{test_path}')
""").fetchone()

expected_rows = test_summary[0]
expected_units = float(test_summary[1])

print(f"Test rows  : {expected_rows:,}")
print(f"Actual units: {expected_units:,.0f}")
print(f"Start date : {test_summary[2]}")
print(f"End date   : {test_summary[3]}")

# ============================================================
# PREPARE OUTPUT
# ============================================================

if OUTPUT_FILE.exists():
    OUTPUT_FILE.unlink()

writer = None

total_rows = 0
total_actual = 0.0
total_predicted = 0.0
total_absolute_error = 0.0
total_squared_error = 0.0
total_ape = 0.0
nonzero_actual_rows = 0

batch_results = []

# ============================================================
# BATCH-WISE TEST PREDICTION
# ============================================================

print("\n========== GENERATING TEST PREDICTIONS ==========")

batch_start = TEST_START
batch_number = 0

try:
    while batch_start <= TEST_END:

        batch_number += 1
        batch_end = min(
            batch_start + timedelta(days=BATCH_DAYS - 1),
            TEST_END
        )

        print(
            f"\nBatch {batch_number}: "
            f"{batch_start} to {batch_end}"
        )

        query = f"""
        SELECT
            item_id,
            store_id,
            CAST(date AS DATE) AS date,
            {", ".join(FEATURES)},
            CAST({TARGET} AS DOUBLE) AS actual_units
        FROM read_parquet('{test_path}')
        WHERE date >= DATE '{batch_start}'
          AND date <= DATE '{batch_end}'
        ORDER BY date, item_id, store_id
        """

        batch_df = con.execute(query).fetchdf()

        if batch_df.empty:
            raise RuntimeError(
                f"No test data found for batch {batch_number}"
            )

        identifiers = batch_df[
            ["item_id", "store_id", "date"]
        ].copy()

        X_batch = batch_df[FEATURES].astype("float32")
        actual = batch_df["actual_units"].to_numpy(
            dtype=np.float64
        )

        predictions = model.predict(
            X_batch,
            num_iteration=model.best_iteration_
        )

        predictions = np.maximum(predictions, 0)

        absolute_errors = np.abs(actual - predictions)

        squared_errors = (actual - predictions) ** 2

        nonzero_mask = actual != 0

        batch_ape = np.sum(
            absolute_errors[nonzero_mask]
            / actual[nonzero_mask]
        )

        batch_nonzero = int(np.sum(nonzero_mask))

        # ----------------------------------------------------
        # BUILD PREDICTION OUTPUT
        # ----------------------------------------------------

        identifiers["actual_units"] = actual
        identifiers["predicted_units"] = predictions
        identifiers["absolute_error"] = absolute_errors

        table = pa.Table.from_pandas(
            identifiers,
            preserve_index=False
        )

        if writer is None:
            writer = pq.ParquetWriter(
                OUTPUT_FILE,
                table.schema,
                compression="zstd"
            )

        writer.write_table(table)

        # ----------------------------------------------------
        # UPDATE GLOBAL METRICS
        # ----------------------------------------------------

        rows = len(batch_df)

        total_rows += rows
        total_actual += float(np.sum(actual))
        total_predicted += float(np.sum(predictions))
        total_absolute_error += float(np.sum(absolute_errors))
        total_squared_error += float(np.sum(squared_errors))
        total_ape += float(batch_ape)
        nonzero_actual_rows += batch_nonzero

        batch_mae = float(np.mean(absolute_errors))

        batch_wape = (
            float(np.sum(absolute_errors))
            / max(float(np.sum(actual)), 1)
            * 100
        )

        batch_results.append({
            "batch": batch_number,
            "start": batch_start,
            "end": batch_end,
            "rows": rows,
            "mae": batch_mae,
            "wape": batch_wape
        })

        print(f"Rows       : {rows:,}")
        print(f"MAE        : {batch_mae:.4f}")
        print(f"WAPE       : {batch_wape:.4f}%")
        print(f"Total done : {total_rows:,}")

        del batch_df, identifiers, X_batch
        del actual, predictions, absolute_errors
        del squared_errors, table
        gc.collect()

        batch_start = batch_end + timedelta(days=1)

finally:
    if writer is not None:
        writer.close()

# ============================================================
# FINAL LIGHTGBM METRICS
# ============================================================

print("\n========== LIGHTGBM TEST METRICS ==========")

mae = total_absolute_error / total_rows

rmse = np.sqrt(
    total_squared_error / total_rows
)

wape = (
    total_absolute_error
    / max(total_actual, 1)
    * 100
)

mape = (
    total_ape
    / max(nonzero_actual_rows, 1)
    * 100
)

print(f"Test rows : {total_rows:,}")
print(f"MAE       : {mae:.4f}")
print(f"RMSE      : {rmse:.4f}")
print(f"WAPE      : {wape:.4f}%")
print(f"MAPE      : {mape:.4f}%")

# ============================================================
# BASELINE METRICS ON THE SAME TEST DATA
# ============================================================

print("\n========== BASELINE COMPARISON ==========")

baseline_metrics = con.execute(f"""
SELECT
    COUNT(*) AS rows,
    AVG(absolute_error) AS mae,
    SQRT(
        AVG(POWER(actual_units - predicted_units, 2))
    ) AS rmse,
    SUM(absolute_error)
        / NULLIF(SUM(actual_units), 0) * 100 AS wape,
    AVG(
        absolute_percentage_error
    ) FILTER (
        WHERE absolute_percentage_error IS NOT NULL
    ) * 100 AS mape

FROM read_parquet('{baseline_path}')
""").fetchone()

baseline_rows = baseline_metrics[0]
baseline_mae = float(baseline_metrics[1])
baseline_rmse = float(baseline_metrics[2])
baseline_wape = float(baseline_metrics[3])
baseline_mape = float(baseline_metrics[4])

print(f"{'Metric':<12} {'Baseline':>14} {'LightGBM':>14}")
print("-" * 43)
print(f"{'MAE':<12} {baseline_mae:>14.4f} {mae:>14.4f}")
print(f"{'RMSE':<12} {baseline_rmse:>14.4f} {rmse:>14.4f}")
print(f"{'WAPE':<12} {baseline_wape:>13.4f}% {wape:>13.4f}%")
print(f"{'MAPE':<12} {baseline_mape:>13.4f}% {mape:>13.4f}%")

wape_improvement = (
    (baseline_wape - wape)
    / baseline_wape
    * 100
)

print(
    f"\nRelative WAPE improvement: "
    f"{wape_improvement:.2f}%"
)

# ============================================================
# VALIDATION CHECKS
# ============================================================

print("\n========== VALIDATION CHECKS ==========")

checks = {
    "All test rows predicted": total_rows == expected_rows,
    "Baseline row count matches": baseline_rows == expected_rows,
    "Actual units preserved": abs(total_actual - expected_units) < 0.01,
    "Prediction output exists": OUTPUT_FILE.exists(),
    "All batches completed": batch_start > TEST_END
}

all_passed = all(checks.values())

for name, passed in checks.items():
    print(f"{name:<40}: {'PASS' if passed else 'FAIL'}")

# ============================================================
# SAVE REPORT
# ============================================================

report = f"""
===========================================================================
STOCKPILOT AI - FINAL LIGHTGBM TEST EVALUATION
===========================================================================

MODEL
LightGBM Regressor
Best iteration: {model.best_iteration_}

TEST PERIOD
Start: {TEST_START}
End  : {TEST_END}

DATA SUMMARY
Expected rows: {expected_rows:,}
Predicted rows: {total_rows:,}
Actual units: {total_actual:,.0f}
Predicted units: {total_predicted:,.0f}
Batches: {batch_number}

SAME TEST PERIOD MODEL COMPARISON

Metric          Baseline          LightGBM
MAE             {baseline_mae:.6f}       {mae:.6f}
RMSE            {baseline_rmse:.6f}       {rmse:.6f}
WAPE            {baseline_wape:.6f}%      {wape:.6f}%
MAPE            {baseline_mape:.6f}%      {mape:.6f}%

RELATIVE WAPE IMPROVEMENT
{wape_improvement:.4f}%

LIGHTGBM TEST METRICS
MAE  : {mae:.6f}
RMSE : {rmse:.6f}
WAPE : {wape:.6f}%
MAPE : {mape:.6f}%

BATCH PERFORMANCE
"""

for result in batch_results:
    report += (
        f"\nBatch {result['batch']}: "
        f"{result['start']} to {result['end']} | "
        f"Rows: {result['rows']:,} | "
        f"MAE: {result['mae']:.6f} | "
        f"WAPE: {result['wape']:.6f}%"
    )

report += "\n\nVALIDATION CHECKS\n"

for name, passed in checks.items():
    report += f"\n{name}: {'PASS' if passed else 'FAIL'}"

report += (
    "\n\nOVERALL STATUS: "
    + ("ALL CHECKS PASSED" if all_passed else "VALIDATION FAILED")
)

REPORT_FILE.write_text(report, encoding="utf-8")

# ============================================================
# FINAL OUTPUT
# ============================================================

con.close()
gc.collect()

print("\n========== OUTPUT FILES ==========")
print(f"Predictions: {OUTPUT_FILE}")
print(f"Report     : {REPORT_FILE}")

print("\n" + "=" * 75)
print(
    "LIGHTGBM TEST EVALUATION COMPLETED SUCCESSFULLY"
    if all_passed
    else "LIGHTGBM TEST EVALUATION FAILED"
)
print("=" * 75)

if not all_passed:
    raise RuntimeError("One or more test evaluation checks failed.")
