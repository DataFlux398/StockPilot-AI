
from pathlib import Path
import duckdb
import joblib
import numpy as np
import pandas as pd
import gc

# ============================================================
# STOCKPILOT AI - 28 DAY RECURSIVE DEMAND FORECASTING
# ============================================================

ROOT = Path(__file__).resolve().parents[1]

MODEL_FILE = ROOT / "models/lightgbm_demand_forecasting.pkl"
TEST_FILE = ROOT / "data/processed/forecasting_training_data_v1/test.parquet"

CALENDAR_FILE = ROOT / "data/raw/calendar.csv"
PRICE_FILE = ROOT / "data/raw/sell_prices.csv/sell_prices.csv"

OUTPUT_DIR = ROOT / "data/processed/demand_forecasts_v1"
OUTPUT_FILE = OUTPUT_DIR / "28_day_demand_forecasts.parquet"

REPORT_DIR = ROOT / "reports"
REPORT_FILE = REPORT_DIR / "28_day_forecasting_report.txt"

TEMP_DIR = ROOT / "temp/duckdb"

FORECAST_DAYS = 28
LAST_HISTORY_DATE = pd.Timestamp("2016-04-24")
FORECAST_START = LAST_HISTORY_DATE + pd.Timedelta(days=1)
FORECAST_END = FORECAST_START + pd.Timedelta(days=FORECAST_DAYS - 1)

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

for directory in [OUTPUT_DIR, REPORT_DIR, TEMP_DIR]:
    directory.mkdir(parents=True, exist_ok=True)

print("=" * 75)
print("STOCKPILOT AI - 28 DAY RECURSIVE DEMAND FORECASTING")
print("=" * 75)

# ============================================================
# INPUT VALIDATION
# ============================================================

for file_path in [MODEL_FILE, TEST_FILE, CALENDAR_FILE, PRICE_FILE]:
    if not file_path.exists():
        raise FileNotFoundError(f"Required file not found: {file_path}")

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

# ============================================================
# LOAD LAST 28 DAYS OF HISTORICAL SALES
# ============================================================

print("\n========== LOADING HISTORICAL SALES ==========")

test_path = TEST_FILE.as_posix()

history_start = LAST_HISTORY_DATE - pd.Timedelta(days=27)

history_df = con.execute(f"""
    SELECT
        item_id,
        store_id,
        CAST(date AS DATE) AS date,
        CAST(target_units_sold AS DOUBLE) AS units_sold
    FROM read_parquet('{test_path}')
    WHERE date >= DATE '{history_start.date()}'
      AND date <= DATE '{LAST_HISTORY_DATE.date()}'
    ORDER BY item_id, store_id, date
""").fetchdf()

print(f"Historical rows : {len(history_df):,}")
print(f"History start   : {history_start.date()}")
print(f"History end     : {LAST_HISTORY_DATE.date()}")

# ============================================================
# BUILD PRODUCT-STORE HISTORY MATRIX
# ============================================================

print("\n========== BUILDING PRODUCT-STORE HISTORY ==========")

history_pivot = history_df.pivot(
    index=["item_id", "store_id"],
    columns="date",
    values="units_sold"
)

expected_dates = pd.date_range(
    start=history_start,
    end=LAST_HISTORY_DATE,
    freq="D"
)

history_pivot = history_pivot.reindex(columns=expected_dates)

if history_pivot.isna().any().any():
    missing = int(history_pivot.isna().sum().sum())
    raise ValueError(
        f"Historical sales matrix has {missing:,} missing values."
    )

history_values = history_pivot.to_numpy(dtype=np.float32)

pairs_df = history_pivot.index.to_frame(index=False)

del history_df, history_pivot
gc.collect()

product_store_count = len(pairs_df)

print(f"Product-store combinations: {product_store_count:,}")
print(f"Historical days           : {history_values.shape[1]}")

if history_values.shape[1] != 28:
    raise ValueError("Exactly 28 historical days are required.")

# ============================================================
# LOAD FUTURE CALENDAR AND SELLING PRICES
# ============================================================

print("\n========== LOADING FUTURE CALENDAR AND PRICES ==========")

calendar_path = CALENDAR_FILE.as_posix()
price_path = PRICE_FILE.as_posix()

con.register("forecast_pairs", pairs_df)

future_lookup = con.execute(f"""
    SELECT
        p.item_id,
        p.store_id,
        CAST(c.date AS DATE) AS date,
        sp.sell_price,

        CAST(dayofweek(c.date) AS INTEGER) AS day_of_week,
        CAST(day(c.date) AS INTEGER) AS day_of_month,
        CAST(weekofyear(c.date) AS INTEGER) AS week_of_year,
        CAST(month(c.date) AS INTEGER) AS month,
        CAST(quarter(c.date) AS INTEGER) AS quarter,

        CASE
            WHEN dayofweek(c.date) IN (0, 6) THEN 1
            ELSE 0
        END AS is_weekend

    FROM forecast_pairs p

    CROSS JOIN read_csv_auto('{calendar_path}') c

    LEFT JOIN read_csv_auto('{price_path}') sp
        ON p.store_id = sp.store_id
        AND p.item_id = sp.item_id
        AND c.wm_yr_wk = sp.wm_yr_wk

    WHERE CAST(c.date AS DATE)
        BETWEEN DATE '{FORECAST_START.date()}'
        AND DATE '{FORECAST_END.date()}'

    ORDER BY p.item_id, p.store_id, c.date
""").fetchdf()

con.unregister("forecast_pairs")

expected_lookup_rows = product_store_count * FORECAST_DAYS

print(f"Future lookup rows : {len(future_lookup):,}")
print(f"Expected rows      : {expected_lookup_rows:,}")

if len(future_lookup) != expected_lookup_rows:
    raise ValueError(
        "Future calendar/price lookup does not contain the expected rows."
    )

if future_lookup["date"].nunique() != FORECAST_DAYS:
    raise ValueError("Future calendar does not contain all 28 dates.")

missing_price_count = int(future_lookup["sell_price"].isna().sum())

print(f"Missing future prices: {missing_price_count:,}")

# ============================================================
# RECURSIVE FORECASTING
# ============================================================

print("\n========== GENERATING 28-DAY FORECASTS ==========")

if OUTPUT_FILE.exists():
    OUTPUT_FILE.unlink()

forecast_results = []

for day_number in range(FORECAST_DAYS):

    forecast_date = FORECAST_START + pd.Timedelta(days=day_number)

    print(
        f"\nForecast day {day_number + 1}/{FORECAST_DAYS}: "
        f"{forecast_date.date()}"
    )

    # --------------------------------------------------------
    # Extract historical lag features
    # --------------------------------------------------------

    lag_1 = history_values[:, -1]
    lag_7 = history_values[:, -7]
    lag_14 = history_values[:, -14]
    lag_28 = history_values[:, -28]

    rolling_mean_7 = np.mean(
        history_values[:, -7:],
        axis=1
    )

    rolling_mean_28 = np.mean(
        history_values,
        axis=1
    )

    rolling_std_28 = np.std(
        history_values,
        axis=1,
        ddof=0
    )

    # --------------------------------------------------------
    # Get date-specific calendar and price data
    # --------------------------------------------------------

    day_lookup = future_lookup[
        future_lookup["date"] == forecast_date
    ].copy()

    day_lookup = day_lookup.merge(
        pairs_df,
        on=["item_id", "store_id"],
        how="right",
        validate="one_to_one"
    )

    if len(day_lookup) != product_store_count:
        raise ValueError("Product-store lookup mismatch.")

    # --------------------------------------------------------
    # Prepare model features
    # --------------------------------------------------------

    X_future = pd.DataFrame({
        "lag_1": lag_1,
        "lag_7": lag_7,
        "lag_14": lag_14,
        "lag_28": lag_28,
        "rolling_mean_7": rolling_mean_7,
        "rolling_mean_28": rolling_mean_28,
        "rolling_std_28": rolling_std_28,
        "day_of_week": day_lookup["day_of_week"].to_numpy(),
        "day_of_month": day_lookup["day_of_month"].to_numpy(),
        "week_of_year": day_lookup["week_of_year"].to_numpy(),
        "month": day_lookup["month"].to_numpy(),
        "quarter": day_lookup["quarter"].to_numpy(),
        "is_weekend": day_lookup["is_weekend"].to_numpy(),
        "sell_price": day_lookup["sell_price"].to_numpy()
    })

    X_future = X_future[FEATURES].astype("float32")

    # --------------------------------------------------------
    # Generate predictions
    # --------------------------------------------------------

    predictions = model.predict(
        X_future,
        num_iteration=model.best_iteration_
    )

    predictions = np.maximum(predictions, 0)

    # --------------------------------------------------------
    # Save daily results in memory
    # --------------------------------------------------------

    daily_result = pairs_df.copy()

    daily_result["forecast_date"] = forecast_date
    daily_result["predicted_units"] = predictions.astype(np.float32)
    daily_result["sell_price"] = day_lookup["sell_price"].to_numpy()

    forecast_results.append(daily_result)

    # --------------------------------------------------------
    # Recursive update
    # --------------------------------------------------------

    history_values = np.column_stack([
        history_values[:, 1:],
        predictions.astype(np.float32)
    ])

    print(f"Product-store forecasts: {len(predictions):,}")
    print(f"Total predicted demand : {predictions.sum():,.2f}")

    del X_future, day_lookup, daily_result, predictions
    gc.collect()

# ============================================================
# COMBINE AND SAVE FORECASTS
# ============================================================

print("\n========== SAVING FORECAST RESULTS ==========")

forecast_df = pd.concat(
    forecast_results,
    ignore_index=True
)

forecast_df = forecast_df.sort_values(
    ["item_id", "store_id", "forecast_date"]
).reset_index(drop=True)

forecast_df.to_parquet(
    OUTPUT_FILE,
    index=False,
    compression="zstd"
)

print(f"Forecast rows: {len(forecast_df):,}")
print(f"Output file  : {OUTPUT_FILE}")

# ============================================================
# FORECAST SUMMARY
# ============================================================

print("\n========== FORECAST SUMMARY ==========")

total_forecast = float(forecast_df["predicted_units"].sum())

average_daily_demand = float(
    forecast_df["predicted_units"].mean()
)

forecast_7_day = float(
    forecast_df.loc[
        forecast_df["forecast_date"] <=
        FORECAST_START + pd.Timedelta(days=6),
        "predicted_units"
    ].sum()
)

forecast_28_day = total_forecast

daily_summary = forecast_df.groupby(
    "forecast_date"
)["predicted_units"].sum()

weekly_summary = (
    forecast_df.assign(
        forecast_week=lambda x:
            ((x["forecast_date"] - FORECAST_START).dt.days // 7) + 1
    )
    .groupby("forecast_week")["predicted_units"]
    .sum()
)

print(f"Products             : {forecast_df['item_id'].nunique():,}")
print(f"Stores               : {forecast_df['store_id'].nunique():,}")
print(f"Product-store pairs  : {product_store_count:,}")
print(f"Forecast days        : {forecast_df['forecast_date'].nunique()}")
print(f"28-day total demand  : {total_forecast:,.2f}")
print(f"First 7-day demand   : {forecast_7_day:,.2f}")
print(f"Average daily demand : {average_daily_demand:.4f}")

print("\nWeekly forecast demand:")

for week, demand in weekly_summary.items():
    print(f"Week {week}: {demand:,.2f}")

# ============================================================
# VALIDATION
# ============================================================

print("\n========== FORECAST VALIDATION ==========")

checks = {
    "All 28 forecast dates generated":
        forecast_df["forecast_date"].nunique() == 28,

    "All product-store combinations forecast":
        len(forecast_df) == product_store_count * 28,

    "No missing predictions":
        forecast_df["predicted_units"].isna().sum() == 0,

    "No negative predictions":
        (forecast_df["predicted_units"] < 0).sum() == 0,

    "No duplicate product-store-date rows":
        not forecast_df.duplicated(
            ["item_id", "store_id", "forecast_date"]
        ).any(),

    "Forecast output file exists":
        OUTPUT_FILE.exists(),

    "Forecast total is valid":
        np.isfinite(total_forecast)
}

for name, passed in checks.items():
    print(f"{name:<45}: {'PASS' if passed else 'FAIL'}")

all_passed = all(checks.values())

# ============================================================
# SAVE REPORT
# ============================================================

report = f"""
===========================================================================
STOCKPILOT AI - 28 DAY DEMAND FORECASTING REPORT
===========================================================================

MODEL
LightGBM Regressor
Recursive forecasting strategy

FORECAST PERIOD
Start date: {FORECAST_START.date()}
End date  : {FORECAST_END.date()}
Horizon   : {FORECAST_DAYS} days

DATA SUMMARY
Products              : {forecast_df['item_id'].nunique():,}
Stores                : {forecast_df['store_id'].nunique():,}
Product-store pairs   : {product_store_count:,}
Forecast records      : {len(forecast_df):,}

DEMAND FORECAST
28-day total demand   : {total_forecast:,.2f}
First 7-day demand    : {forecast_7_day:,.2f}
Average daily demand  : {average_daily_demand:.4f}

WEEKLY FORECAST
{weekly_summary.to_string()}

DAILY FORECAST
{daily_summary.to_string()}

MISSING FUTURE PRICES
{missing_price_count:,}

VALIDATION CHECKS
"""

for name, passed in checks.items():
    report += f"\n{name}: {'PASS' if passed else 'FAIL'}"

report += (
    "\n\nOVERALL STATUS: "
    + ("ALL CHECKS PASSED" if all_passed else "VALIDATION FAILED")
)

report += f"""

OUTPUT FILE
{OUTPUT_FILE}
"""

REPORT_FILE.write_text(report, encoding="utf-8")

print("\n========== OUTPUT FILES ==========")
print(f"Forecasts: {OUTPUT_FILE}")
print(f"Report   : {REPORT_FILE}")

# ============================================================
# CLEANUP
# ============================================================

con.close()

del forecast_df, forecast_results, future_lookup
del history_values, pairs_df
gc.collect()

print("\n" + "=" * 75)

if all_passed:
    print("28-DAY DEMAND FORECASTING COMPLETED SUCCESSFULLY")
else:
    print("FORECAST VALIDATION FAILED")

print("=" * 75)

if not all_passed:
    raise RuntimeError("One or more forecasting checks failed.")
