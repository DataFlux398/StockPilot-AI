
from pathlib import Path
import pandas as pd

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT_PATH = Path("D:/StockPilot-AI")

SALES_PATH = (
    PROJECT_PATH / "data" / "raw"
    / "sales_train_validation.csv"
    / "sales_train_validation.csv"
)

CALENDAR_PATH = (
    PROJECT_PATH / "data" / "processed"
    / "sales_day_calendar.csv"
)

OUTPUT_PATH = (
    PROJECT_PATH / "data" / "processed"
    / "daily_sales"
)

# ==========================================
# CONFIGURATION
# ==========================================

CHUNK_SIZE = 100
EXPECTED_ROWS = 30490 * 1913
EXPECTED_DAYS = 1913

IDENTIFICATION_COLUMNS = [
    "id", "item_id", "dept_id",
    "cat_id", "store_id", "state_id"
]

SALES_COLUMNS = [
    f"d_{i}" for i in range(1, 1914)
]

REQUIRED_COLUMNS = IDENTIFICATION_COLUMNS + SALES_COLUMNS

# ==========================================
# SAFETY CHECKS
# ==========================================

print("Checking input files...")

if not SALES_PATH.exists():
    raise FileNotFoundError(f"Sales file not found: {SALES_PATH}")

if not CALENDAR_PATH.exists():
    raise FileNotFoundError(f"Calendar mapping not found: {CALENDAR_PATH}")

OUTPUT_PATH.mkdir(parents=True, exist_ok=True)

if (OUTPUT_PATH / "_SUCCESS").exists():
    raise FileExistsError(
        "A completed daily sales dataset already exists. "
        "Do not overwrite it."
    )

existing_files = list(OUTPUT_PATH.rglob("*.parquet"))

if existing_files:
    raise FileExistsError(
        "Existing Parquet files detected. "
        "Stop and inspect the output folder before processing."
    )

# ==========================================
# LOAD AND VALIDATE CALENDAR
# ==========================================

print("\nLoading calendar mapping...")

calendar = pd.read_csv(CALENDAR_PATH)
calendar["date"] = pd.to_datetime(calendar["date"])

if len(calendar) != EXPECTED_DAYS:
    raise ValueError("Calendar mapping must contain 1,913 rows.")

if calendar["d"].nunique() != EXPECTED_DAYS:
    raise ValueError("Duplicate sales-day labels detected.")

date_lookup = calendar.set_index("d")["date"].to_dict()

if len(date_lookup) != EXPECTED_DAYS:
    raise ValueError("Invalid calendar date mapping.")

print("Calendar mapping validated.")

# ==========================================
# PROCESS SALES IN CHUNKS
# ==========================================

print("\nStarting daily sales transformation...")

reader = pd.read_csv(
    SALES_PATH,
    usecols=REQUIRED_COLUMNS,
    chunksize=CHUNK_SIZE
)

total_output_rows = 0
chunk_number = 0

for chunk in reader:

    chunk_number += 1

    daily_sales = chunk.melt(
        id_vars=IDENTIFICATION_COLUMNS,
        value_vars=SALES_COLUMNS,
        var_name="d",
        value_name="units_sold"
    )

    # Map sales days to actual dates
    daily_sales["date"] = daily_sales["d"].map(date_lookup)

    if daily_sales["date"].isnull().any():
        raise ValueError(
            f"Missing date mapping in chunk {chunk_number}"
        )

    # Extract year
    daily_sales["year"] = (
        daily_sales["date"].dt.year.astype("int16")
    )

    # Select output columns
    daily_sales = daily_sales[
        [
            "id", "item_id", "dept_id",
            "cat_id", "store_id", "state_id",
            "d", "date", "year", "units_sold"
        ]
    ]

    # Save year-wise Parquet files
    for year, year_data in daily_sales.groupby("year"):

        year_folder = OUTPUT_PATH / f"year={year}"
        year_folder.mkdir(parents=True, exist_ok=True)

        output_file = (
            year_folder / f"chunk_{chunk_number:04d}.parquet"
        )

        year_data.to_parquet(
            output_file,
            index=False,
            compression="snappy"
        )

    total_output_rows += len(daily_sales)

    print(
        f"Chunk {chunk_number} | "
        f"Generated: {len(daily_sales):,} | "
        f"Total: {total_output_rows:,}"
    )

# ==========================================
# FINAL VALIDATION
# ==========================================

print("\n========== FINAL VALIDATION ==========")

print("Chunks Processed:", chunk_number)
print("Actual Rows:", f"{total_output_rows:,}")
print("Expected Rows:", f"{EXPECTED_ROWS:,}")

if total_output_rows != EXPECTED_ROWS:
    raise ValueError(
        "Row count mismatch! Output is incomplete."
    )

# Create completion marker only after successful processing
(OUTPUT_PATH / "_SUCCESS").write_text(
    "Daily sales transformation completed successfully."
)

print("\nDaily sales transformation completed successfully!")
print("Output Folder:", OUTPUT_PATH)
