
from pathlib import Path
import duckdb

# ============================================================
# STOCKPILOT AI - MEMORY-EFFICIENT TRAINING DATA PREPARATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent

FEATURE_FILE = (
    BASE_DIR / "data" / "processed" /
    "forecasting_features_v1" / "forecasting_features.parquet"
)

OUTPUT_DIR = (
    BASE_DIR / "data" / "processed" /
    "forecasting_training_data_v1"
)

REPORT_DIR = BASE_DIR / "reports"
REPORT_DIR.mkdir(parents=True, exist_ok=True)

REPORT_FILE = REPORT_DIR / "forecasting_training_data_validation.txt"

TEMP_DIR = BASE_DIR / "temp" / "duckdb"
TEMP_DIR.mkdir(parents=True, exist_ok=True)

SPLITS = {
    "train": ("2011-01-29", "2015-03-31"),
    "validation": ("2015-04-01", "2015-09-30"),
    "test": ("2015-10-01", "2016-04-24")
}

FEATURE_COLUMNS = """
    lag_1 IS NOT NULL
    AND lag_7 IS NOT NULL
    AND lag_14 IS NOT NULL
    AND lag_28 IS NOT NULL
    AND rolling_mean_7 IS NOT NULL
    AND rolling_mean_28 IS NOT NULL
    AND rolling_std_28 IS NOT NULL
"""

print("=" * 75)
print("STOCKPILOT AI - TRAINING DATA PREPARATION")
print("=" * 75)

if not FEATURE_FILE.exists():
    raise FileNotFoundError(FEATURE_FILE)

if OUTPUT_DIR.exists():
    raise FileExistsError(
        f"Output folder already exists: {OUTPUT_DIR}\n"
        "Remove the previous incomplete output folder before running."
    )

OUTPUT_DIR.mkdir(parents=True)

con = duckdb.connect()

try:
    # --------------------------------------------------------
    # 1. MEMORY CONFIGURATION
    # --------------------------------------------------------

    print("\n========== DUCKDB CONFIGURATION ==========")

    con.execute("SET memory_limit = '700MB'")
    con.execute("SET threads = 1")
    con.execute("SET preserve_insertion_order = false")
    con.execute(
        f"SET temp_directory = '{TEMP_DIR.as_posix()}'"
    )

    print("Memory limit : 700 MB")
    print("Threads      : 1")
    print("Insertion order preservation: OFF")

    # --------------------------------------------------------
    # 2. LOAD SOURCE VIEW
    # --------------------------------------------------------

    feature_path = FEATURE_FILE.as_posix().replace("'", "''")

    con.execute(f"""
        CREATE VIEW features AS
        SELECT *
        FROM read_parquet('{feature_path}')
    """)

    source = con.execute("""
        SELECT COUNT(*), SUM(units_sold)
        FROM features
    """).fetchone()

    print("\n========== SOURCE VALIDATION ==========")
    print(f"Source rows : {source[0]:,}")
    print(f"Source units: {source[1]:,}")

    # --------------------------------------------------------
    # 3. EXPORT EACH SPLIT SEPARATELY
    # --------------------------------------------------------

    print("\n========== EXPORTING DATASETS ==========")

    output_results = {}

    for split_name, (start_date, end_date) in SPLITS.items():

        output_file = OUTPUT_DIR / f"{split_name}.parquet"
        output_path = output_file.as_posix().replace("'", "''")

        print(f"\nPreparing {split_name.upper()} dataset...")
        print(f"Date range: {start_date} to {end_date}")

        query = f"""
            COPY (
                SELECT
                    *,
                    units_sold AS target_units_sold
                FROM features
                WHERE date BETWEEN DATE '{start_date}'
                               AND DATE '{end_date}'
                  AND {FEATURE_COLUMNS}
            )
            TO '{output_path}'
            (
                FORMAT PARQUET,
                COMPRESSION ZSTD,
                ROW_GROUP_SIZE 50000
            )
        """

        con.execute(query)

        print(f"Saved: {output_file}")

    # --------------------------------------------------------
    # 4. VALIDATE EACH GENERATED FILE
    # --------------------------------------------------------

    print("\n========== DATASET VALIDATION ==========")

    checks = []
    validation_results = {}

    for split_name, (start_date, end_date) in SPLITS.items():

        output_file = OUTPUT_DIR / f"{split_name}.parquet"
        output_path = output_file.as_posix().replace("'", "''")

        stats = con.execute(f"""
            SELECT
                COUNT(*),
                SUM(target_units_sold),
                MIN(date),
                MAX(date),
                COUNT(*) FILTER (
                    WHERE target_units_sold IS NULL
                ),
                COUNT(*) FILTER (
                    WHERE lag_28 IS NULL
                       OR rolling_mean_28 IS NULL
                       OR rolling_std_28 IS NULL
                )
            FROM read_parquet('{output_path}')
        """).fetchone()

        validation_results[split_name] = stats

        print(f"\n{split_name.upper()} DATASET")
        print(f"Rows                : {stats[0]:,}")
        print(f"Units sold          : {stats[1]:,}")
        print(f"Date range          : {stats[2]} to {stats[3]}")
        print(f"Missing targets     : {stats[4]:,}")
        print(f"Incomplete features : {stats[5]:,}")

        checks.append((
            f"{split_name} has records",
            stats[0] > 0
        ))

        checks.append((
            f"{split_name} date boundaries",
            str(stats[2]) >= start_date
            and str(stats[3]) <= end_date
        ))

        checks.append((
            f"{split_name} has no missing targets",
            stats[4] == 0
        ))

        checks.append((
            f"{split_name} has complete features",
            stats[5] == 0
        ))

    # --------------------------------------------------------
    # 5. CHECK TOTALS
    # --------------------------------------------------------

    print("\n========== FINAL VALIDATION ==========")

    total_rows = sum(
        result[0] for result in validation_results.values()
    )

    total_units = sum(
        result[1] for result in validation_results.values()
    )

    checks.append((
        "All three datasets generated",
        all(
            (OUTPUT_DIR / f"{name}.parquet").exists()
            for name in SPLITS
        )
    ))

    checks.append((
        "Combined prepared rows are valid",
        total_rows > 0
    ))

    checks.append((
        "Combined sales totals are valid",
        total_units > 0
    ))

    for name, passed in checks:
        print(f"{name:40}: {'PASS' if passed else 'FAIL'}")

    all_passed = all(passed for _, passed in checks)

    # --------------------------------------------------------
    # 6. SAVE REPORT
    # --------------------------------------------------------

    with open(REPORT_FILE, "w", encoding="utf-8") as report:

        report.write(
            "STOCKPILOT AI - TRAINING DATA VALIDATION\n"
        )
        report.write("=" * 65 + "\n\n")

        report.write(f"Source rows: {source[0]:,}\n")
        report.write(f"Source units: {source[1]:,}\n\n")

        for split_name, stats in validation_results.items():
            report.write(f"{split_name.upper()} DATASET\n")
            report.write(f"Rows: {stats[0]:,}\n")
            report.write(f"Units: {stats[1]:,}\n")
            report.write(f"Date range: {stats[2]} to {stats[3]}\n\n")

        report.write(f"Combined rows: {total_rows:,}\n")
        report.write(f"Combined units: {total_units:,}\n\n")

        for name, passed in checks:
            report.write(
                f"{name}: {'PASS' if passed else 'FAIL'}\n"
            )

        report.write(
            f"\nOVERALL RESULT: {'PASS' if all_passed else 'FAIL'}\n"
        )

    print(f"\nReport saved: {REPORT_FILE}")

    if not all_passed:
        raise RuntimeError("Training dataset validation failed.")

    print("\nAll training data validation checks passed.")

finally:
    con.close()

print("\n" + "=" * 75)
print("TRAINING DATA PREPARATION COMPLETED")
print("=" * 75)
