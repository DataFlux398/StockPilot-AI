
from pathlib import Path
import ast
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]

print("=" * 75)
print("STOCKPILOT AI - FINAL PROJECT VALIDATION")
print("=" * 75)

checks = []
details = []

def check_file(label, path):
    passed = path.is_file() and path.stat().st_size > 0
    checks.append((label, passed))
    details.append(f"{label}: {'PASS' if passed else 'FAIL'}")

def check_directory(label, path):
    passed = path.is_dir()
    checks.append((label, passed))
    details.append(f"{label}: {'PASS' if passed else 'FAIL'}")

def check_parquet(label, path, expected_rows=None):
    try:
        metadata = pq.ParquetFile(path).metadata
        rows = metadata.num_rows
        passed = rows > 0

        if expected_rows is not None:
            passed = passed and rows == expected_rows

        checks.append((label, passed))
        details.append(
            f"{label}: {'PASS' if passed else 'FAIL'} "
            f"({rows:,} rows)"
        )
    except Exception as error:
        checks.append((label, False))
        details.append(f"{label}: FAIL ({error})")


print("\n========== PROJECT STRUCTURE ==========")

for folder in [
    "data/raw",
    "data/processed",
    "notebooks",
    "src",
    "database",
    "models",
    "app",
    "reports"
]:
    check_directory(
        f"Folder: {folder}",
        ROOT / folder
    )


print("\n========== DATA ENGINEERING ==========")

check_file(
    "Clean calendar",
    ROOT / "data/processed/calendar_clean.csv"
)

check_file(
    "Calendar mapping",
    ROOT / "data/processed/sales_day_calendar.csv"
)

check_file(
    "Product-store master",
    ROOT / "data/processed/product_store_master.csv"
)

check_directory(
    "Daily sales Parquet dataset",
    ROOT / "data/processed/daily_sales"
)

check_file(
    "Integrated dataset success marker",
    ROOT / "data/processed/sales_price_integrated/_SUCCESS_ALL_YEARS"
)


print("\n========== FORECASTING PIPELINE ==========")

check_parquet(
    "Forecasting features",
    ROOT / "data/processed/forecasting_features_v1/forecasting_features.parquet",
    58327370
)

check_parquet(
    "Training dataset",
    ROOT / "data/processed/forecasting_training_data_v1/train.parquet",
    45582550
)

check_parquet(
    "Validation dataset",
    ROOT / "data/processed/forecasting_training_data_v1/validation.parquet",
    5579670
)

check_parquet(
    "Test dataset",
    ROOT / "data/processed/forecasting_training_data_v1/test.parquet",
    6311430
)

check_parquet(
    "Baseline predictions",
    ROOT / "data/processed/baseline_forecasts_v1/seasonal_naive_predictions.parquet",
    6311430
)

check_file(
    "Trained LightGBM model",
    ROOT / "models/lightgbm_demand_forecasting.pkl"
)

check_parquet(
    "LightGBM test predictions",
    ROOT / "data/processed/lightgbm_forecasts_v1/lightgbm_test_predictions.parquet",
    6311430
)

check_parquet(
    "28-day demand forecasts",
    ROOT / "data/processed/demand_forecasts_v1/28_day_demand_forecasts.parquet",
    853720
)


print("\n========== INVENTORY INTELLIGENCE ==========")

check_parquet(
    "Inventory recommendations",
    ROOT / "data/processed/inventory_recommendations_v1/inventory_recommendations.parquet",
    30490
)


print("\n========== DASHBOARD AND DOCUMENTATION ==========")

dashboard = ROOT / "app/stockpilot_dashboard.py"
check_file("Streamlit dashboard", dashboard)

try:
    ast.parse(dashboard.read_text(encoding="utf-8"))
    syntax_passed = True
except Exception as error:
    syntax_passed = False
    details.append(f"Dashboard Python syntax error: {error}")

checks.append(("Dashboard syntax validation", syntax_passed))

for report in [
    "integrated_dataset_validation.txt",
    "forecasting_features_validation.txt",
    "forecasting_training_data_validation.txt",
    "baseline_forecasting_metrics.txt",
    "lightgbm_training_report.txt",
    "lightgbm_test_evaluation.txt",
    "28_day_forecasting_report.txt",
    "inventory_recommendation_report.txt"
]:
    check_file(
        f"Report: {report}",
        ROOT / "reports" / report
    )


print("\n========== FINAL RESULTS ==========")

for label, passed in checks:
    print(f"{label:<55} {'PASS' if passed else 'FAIL'}")

passed_count = sum(passed for _, passed in checks)
failed_count = len(checks) - passed_count

print("\n" + "=" * 75)
print(f"TOTAL CHECKS : {len(checks)}")
print(f"PASSED       : {passed_count}")
print(f"FAILED       : {failed_count}")

report_text = [
    "STOCKPILOT AI - FINAL PROJECT VALIDATION",
    "=" * 65,
    *details,
    "",
    f"TOTAL CHECKS: {len(checks)}",
    f"PASSED: {passed_count}",
    f"FAILED: {failed_count}",
    "",
    "FINAL STATUS: " + (
        "ALL CHECKS PASSED" if failed_count == 0
        else "VALIDATION ISSUES FOUND"
    )
]

report_path = ROOT / "reports/final_project_validation.txt"
report_path.write_text(
    "\n".join(report_text),
    encoding="utf-8"
)

print(f"\nReport saved: {report_path}")

if failed_count == 0:
    print("\nSTOCKPILOT AI FINAL VALIDATION SUCCESSFUL")
else:
    print("\nSOME VALIDATION CHECKS FAILED")
    raise RuntimeError("Final project validation failed.")

print("=" * 75)
