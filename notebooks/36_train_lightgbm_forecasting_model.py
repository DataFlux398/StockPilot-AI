
from pathlib import Path
import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd
import joblib
import gc

# ============================================================
# STOCKPILOT AI - LIGHTGBM DEMAND FORECASTING
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

DATA_DIR = ROOT / "data/processed/forecasting_training_data_v1"
MODEL_DIR = ROOT / "models"
REPORT_DIR = ROOT / "reports"
TEMP_DIR = ROOT / "temp/duckdb"

TRAIN_FILE = DATA_DIR / "train.parquet"
VALIDATION_FILE = DATA_DIR / "validation.parquet"

MODEL_FILE = MODEL_DIR / "lightgbm_demand_forecasting.pkl"
REPORT_FILE = REPORT_DIR / "lightgbm_training_report.txt"

SAMPLE_SIZE = 2_000_000

for directory in [MODEL_DIR, REPORT_DIR, TEMP_DIR]:
    directory.mkdir(parents=True, exist_ok=True)

print("=" * 75)
print("STOCKPILOT AI - LIGHTGBM DEMAND FORECASTING")
print("=" * 75)

# ============================================================
# INPUT VALIDATION
# ============================================================

for file_path in [TRAIN_FILE, VALIDATION_FILE]:
    if not file_path.exists():
        raise FileNotFoundError(file_path)

# ============================================================
# DUCKDB CONFIGURATION
# ============================================================

con = duckdb.connect()
con.execute("SET memory_limit='700MB'")
con.execute("SET threads=1")
con.execute("SET preserve_insertion_order=false")
con.execute(f"SET temp_directory='{TEMP_DIR.as_posix()}'")

# ============================================================
# FEATURE CONFIGURATION
# ============================================================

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

# ============================================================
# LOAD DETERMINISTIC TRAINING SAMPLE
# ============================================================

print("\n========== LOADING TRAINING SAMPLE ==========")

train_path = TRAIN_FILE.as_posix()
validation_path = VALIDATION_FILE.as_posix()

train_count = con.execute(
    f"SELECT COUNT(*) FROM read_parquet('{train_path}')"
).fetchone()[0]

sample_limit = min(SAMPLE_SIZE, train_count)

print(f"Available training rows: {train_count:,}")
print(f"Requested sample rows  : {sample_limit:,}")

train_df = con.execute(f"""
    SELECT
        {", ".join(FEATURES)},
        {TARGET}
    FROM read_parquet('{train_path}')
    WHERE hash(item_id, store_id, date) % 100 < 5
    LIMIT {sample_limit}
""").fetchdf()

print(f"Actual training sample: {len(train_df):,}")

if len(train_df) == 0:
    raise RuntimeError("Training sample is empty.")

# ============================================================
# LOAD VALIDATION DATA
# ============================================================

print("\n========== LOADING VALIDATION DATA ==========")

validation_df = con.execute(f"""
    SELECT
        {", ".join(FEATURES)},
        {TARGET}
    FROM read_parquet('{validation_path}')
""").fetchdf()

print(f"Validation rows: {len(validation_df):,}")

# ============================================================
# PREPARE DATA
# ============================================================

print("\n========== PREPARING MODEL DATA ==========")

X_train = train_df[FEATURES].astype("float32")
y_train = train_df[TARGET].astype("float32")

X_validation = validation_df[FEATURES].astype("float32")
y_validation = validation_df[TARGET].astype("float32")

del train_df, validation_df
gc.collect()

# ============================================================
# TRAIN LIGHTGBM
# ============================================================

print("\n========== TRAINING LIGHTGBM MODEL ==========")

model = lgb.LGBMRegressor(
    objective="regression",
    n_estimators=500,
    learning_rate=0.05,
    num_leaves=31,
    max_depth=-1,
    subsample=0.8,
    subsample_freq=1,
    colsample_bytree=0.8,
    reg_alpha=0.1,
    reg_lambda=0.1,
    random_state=42,
    n_jobs=2,
    verbosity=-1
)

model.fit(
    X_train,
    y_train,
    eval_set=[(X_validation, y_validation)],
    eval_metric="l1",
    callbacks=[
        lgb.early_stopping(30),
        lgb.log_evaluation(50)
    ]
)

print("\nTraining completed.")
print(f"Best iteration: {model.best_iteration_}")

# ============================================================
# VALIDATION METRICS
# ============================================================

print("\n========== VALIDATION METRICS ==========")

validation_predictions = model.predict(
    X_validation,
    num_iteration=model.best_iteration_
)

validation_predictions = np.maximum(validation_predictions, 0)

validation_actual = y_validation.to_numpy()

absolute_errors = np.abs(
    validation_actual - validation_predictions
)

mae = float(np.mean(absolute_errors))

rmse = float(
    np.sqrt(np.mean((validation_actual - validation_predictions) ** 2))
)

wape = float(
    np.sum(absolute_errors)
    / max(np.sum(validation_actual), 1)
    * 100
)

nonzero_mask = validation_actual != 0

mape = float(
    np.mean(
        absolute_errors[nonzero_mask]
        / validation_actual[nonzero_mask]
    ) * 100
)

print(f"MAE  : {mae:.4f}")
print(f"RMSE : {rmse:.4f}")
print(f"WAPE : {wape:.4f}%")
print(f"MAPE : {mape:.4f}%")

# ============================================================
# FEATURE IMPORTANCE
# ============================================================

print("\n========== FEATURE IMPORTANCE ==========")

importance_df = pd.DataFrame({
    "feature": FEATURES,
    "importance": model.feature_importances_
}).sort_values(
    "importance",
    ascending=False
)

print(importance_df.to_string(index=False))

# ============================================================
# SAVE MODEL
# ============================================================

print("\n========== SAVING MODEL ==========")

joblib.dump(model, MODEL_FILE)

print(f"Model saved: {MODEL_FILE}")

# ============================================================
# SAVE REPORT
# ============================================================

report = f"""
===========================================================================
STOCKPILOT AI - LIGHTGBM TRAINING REPORT
===========================================================================

MODEL
LightGBM Regressor

TRAINING CONFIGURATION
Available training rows : {train_count:,}
Training sample rows    : {len(X_train):,}
Validation rows         : {len(X_validation):,}
Features                : {len(FEATURES)}
Best iteration          : {model.best_iteration_}

VALIDATION METRICS
MAE  : {mae:.6f}
RMSE : {rmse:.6f}
WAPE : {wape:.6f}%
MAPE : {mape:.6f}%

FEATURE IMPORTANCE
{importance_df.to_string(index=False)}

MODEL FILE
{MODEL_FILE}

STATUS
TRAINING COMPLETED
"""

REPORT_FILE.write_text(report, encoding="utf-8")

print(f"Report saved: {REPORT_FILE}")

# ============================================================
# CLEANUP
# ============================================================

con.close()

del X_train, y_train, X_validation, y_validation
del validation_predictions, validation_actual, absolute_errors
gc.collect()

print("\n" + "=" * 75)
print("LIGHTGBM TRAINING PIPELINE COMPLETED")
print("=" * 75)
