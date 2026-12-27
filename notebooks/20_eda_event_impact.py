
from pathlib import Path
import duckdb

# ==========================================
# PROJECT PATHS
# ==========================================

PROJECT_DIR = Path(r"D:\StockPilot-AI")

DATA_DIR = (
    PROJECT_DIR
    / "data"
    / "processed"
    / "sales_price_integrated"
)

CALENDAR_FILE = (
    PROJECT_DIR
    / "data"
    / "processed"
    / "calendar_clean.csv"
)

REPORT_DIR = PROJECT_DIR / "reports"
DATABASE = PROJECT_DIR / "database" / "stockpilot.duckdb"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

YEAR_FILES = [
    DATA_DIR / f"sales_price_{year}.parquet"
    for year in range(2011, 2017)
]

SUCCESS_FILE = DATA_DIR / "_SUCCESS_ALL_YEARS"

# ==========================================
# VALIDATE FILES
# ==========================================

if not SUCCESS_FILE.exists():
    raise FileNotFoundError(
        "Integrated dataset is incomplete."
    )

for file in YEAR_FILES:
    if not file.exists():
        raise FileNotFoundError(
            f"Missing integrated dataset: {file}"
        )

if not CALENDAR_FILE.exists():
    raise FileNotFoundError(
        f"Calendar file not found: {CALENDAR_FILE}"
    )

# ==========================================
# DUCKDB CONNECTION
# ==========================================

con = duckdb.connect(str(DATABASE))

con.execute("SET memory_limit = '1GB'")
con.execute("SET threads = 2")

try:

    # ==========================================
    # CREATE INTEGRATED SALES VIEW
    # ==========================================

    parquet_paths = ", ".join(
        "'" + str(file).replace("\\", "/").replace("'", "''") + "'"
        for file in YEAR_FILES
    )

    calendar_path = (
        str(CALENDAR_FILE)
        .replace("\\", "/")
        .replace("'", "''")
    )

    con.execute(f"""
        CREATE OR REPLACE VIEW integrated_sales AS
        SELECT *
        FROM read_parquet(
            [{parquet_paths}],
            union_by_name = true
        )
    """)

    # ==========================================
    # LOAD CALENDAR DATA
    # ==========================================

    con.execute(f"""
        CREATE OR REPLACE TEMP VIEW calendar_events AS
        SELECT
            CAST(date AS DATE) AS date,
            event_name_1,
            event_type_1,
            event_name_2,
            event_type_2,

            CASE
                WHEN
                    COALESCE(event_name_1, 'No Event') <> 'No Event'
                    OR
                    COALESCE(event_name_2, 'No Event') <> 'No Event'
                THEN 1
                ELSE 0
            END AS has_event

        FROM read_csv_auto(
            '{calendar_path}',
            header = true
        )
    """)

    # ==========================================
    # DAILY SALES AGGREGATION
    # ==========================================

    con.execute("""
        CREATE OR REPLACE TEMP VIEW daily_sales AS
        SELECT
            date,
            SUM(units_sold) AS total_units
        FROM integrated_sales
        GROUP BY date
    """)

    # ==========================================
    # JOIN SALES WITH EVENTS
    # ==========================================

    con.execute("""
        CREATE OR REPLACE TEMP VIEW sales_event_analysis AS
        SELECT
            d.date,
            d.total_units,
            c.has_event,
            c.event_name_1,
            c.event_type_1,
            c.event_name_2,
            c.event_type_2
        FROM daily_sales d
        LEFT JOIN calendar_events c
            ON d.date = c.date
    """)

    # ==========================================
    # VALIDATE EVENT MAPPING
    # ==========================================

    validation = con.execute("""
        SELECT
            COUNT(*) AS total_days,
            COUNT(c.date) AS matched_calendar_days,
            SUM(
                CASE
                    WHEN c.date IS NULL THEN 1
                    ELSE 0
                END
            ) AS unmatched_days
        FROM daily_sales d
        LEFT JOIN calendar_events c
            ON d.date = c.date
    """).fetchone()

    total_days = validation[0]
    matched_days = validation[1]
    unmatched_days = validation[2]

    # ==========================================
    # EVENT VS NON-EVENT COMPARISON
    # ==========================================

    event_comparison = con.execute("""
        SELECT
            CASE
                WHEN has_event = 1
                THEN 'Event Day'
                ELSE 'Non-Event Day'
            END AS day_type,

            COUNT(*) AS selling_days,
            SUM(total_units) AS total_units,
            ROUND(AVG(total_units), 2) AS avg_daily_units,
            MIN(total_units) AS min_daily_units,
            MAX(total_units) AS max_daily_units

        FROM sales_event_analysis

        GROUP BY has_event
        ORDER BY has_event DESC
    """).fetchall()

    # ==========================================
    # EVENT DAY COUNTS
    # ==========================================

    event_counts = con.execute("""
        SELECT
            COUNT(*) AS total_days,
            SUM(has_event) AS event_days,
            SUM(
                CASE
                    WHEN has_event = 0 THEN 1
                    ELSE 0
                END
            ) AS non_event_days
        FROM sales_event_analysis
    """).fetchone()

    event_days = event_counts[1]
    non_event_days = event_counts[2]

    # ==========================================
    # EVENT TYPE ANALYSIS
    # ==========================================

    event_type_results = con.execute("""
        WITH event_types AS (

            SELECT
                date,
                total_units,
                event_type_1 AS event_type
            FROM sales_event_analysis
            WHERE
                event_name_1 IS NOT NULL
                AND event_name_1 <> 'No Event'

            UNION ALL

            SELECT
                date,
                total_units,
                event_type_2 AS event_type
            FROM sales_event_analysis
            WHERE
                event_name_2 IS NOT NULL
                AND event_name_2 <> 'No Event'
        )

        SELECT
            event_type,
            COUNT(DISTINCT date) AS event_days,
            ROUND(
                AVG(total_units), 2
            ) AS avg_daily_units,
            SUM(total_units) AS total_units

        FROM event_types
        GROUP BY event_type
        ORDER BY avg_daily_units DESC
    """).fetchall()

    # ==========================================
    # TOP EVENT NAMES
    # ==========================================

    event_name_results = con.execute("""
        WITH event_names AS (

            SELECT
                date,
                total_units,
                event_name_1 AS event_name
            FROM sales_event_analysis
            WHERE
                event_name_1 IS NOT NULL
                AND event_name_1 <> 'No Event'

            UNION ALL

            SELECT
                date,
                total_units,
                event_name_2 AS event_name
            FROM sales_event_analysis
            WHERE
                event_name_2 IS NOT NULL
                AND event_name_2 <> 'No Event'
        )

        SELECT
            event_name,
            COUNT(DISTINCT date) AS event_days,
            ROUND(AVG(total_units), 2) AS avg_daily_units,
            SUM(total_units) AS total_units

        FROM event_names
        GROUP BY event_name
        ORDER BY avg_daily_units DESC
        LIMIT 15
    """).fetchall()

    # ==========================================
    # EVENT VS NON-EVENT DIFFERENCE
    # ==========================================

    averages = {
        row[0]: row[3]
        for row in event_comparison
    }

    event_avg = averages.get("Event Day")
    non_event_avg = averages.get("Non-Event Day")

    if event_avg is not None and non_event_avg not in (None, 0):
        difference_pct = (
            (event_avg - non_event_avg)
            / non_event_avg
        ) * 100
    else:
        difference_pct = None

    # ==========================================
    # GENERATE REPORT
    # ==========================================

    lines = []

    lines.append("=" * 95)
    lines.append("STOCKPILOT AI - PROMOTION AND EVENT IMPACT ANALYSIS")
    lines.append("=" * 95)

    lines.append("\n--- CALENDAR VALIDATION ---")
    lines.append(f"Total sales days             : {total_days:,}")
    lines.append(f"Matched calendar days        : {matched_days:,}")
    lines.append(f"Unmatched calendar days      : {unmatched_days:,}")

    lines.append("\n--- EVENT DAY SUMMARY ---")
    lines.append(f"Event days                   : {event_days:,}")
    lines.append(f"Non-event days               : {non_event_days:,}")

    lines.append("\n--- EVENT VS NON-EVENT SALES ---")

    lines.append(
        f"{'Day Type':<20} {'Days':>12} "
        f"{'Total Units':>18} {'Avg Daily Units':>20}"
    )

    for row in event_comparison:
        day_type, days, units, avg_units, min_units, max_units = row

        lines.append(
            f"{day_type:<20} {days:>12,} "
            f"{units:>18,} {avg_units:>20,.2f}"
        )

    lines.append("\n--- EVENT TYPE ANALYSIS ---")

    lines.append(
        f"{'Event Type':<20} {'Event Days':>12} "
        f"{'Avg Daily Units':>20} {'Total Units':>18}"
    )

    for row in event_type_results:
        event_type, days, avg_units, units = row

        lines.append(
            f"{str(event_type):<20} {days:>12,} "
            f"{avg_units:>20,.2f} {units:>18,}"
        )

    lines.append("\n--- TOP 15 EVENT NAMES ---")

    lines.append(
        f"{'Event Name':<35} {'Days':>10} "
        f"{'Avg Daily Units':>20} {'Total Units':>18}"
    )

    for row in event_name_results:
        event_name, days, avg_units, units = row

        lines.append(
            f"{str(event_name):<35} {days:>10,} "
            f"{avg_units:>20,.2f} {units:>18,}"
        )

    lines.append("\n--- KEY FINDINGS ---")

    if difference_pct is not None:
        lines.append(
            f"Event-day average sales difference: {difference_pct:+.2f}%"
        )

        if difference_pct > 0:
            lines.append(
                "Average sales were higher on event days."
            )
        elif difference_pct < 0:
            lines.append(
                "Average sales were lower on event days."
            )
        else:
            lines.append(
                "Average sales were equal on both day types."
            )

    lines.append(
        "\nNote: Calendar events are not proof of promotional activity."
    )
    lines.append(
        "Event-day averages are descriptive, not causal."
    )
    lines.append(
        "Seasonality, weekdays, holidays and store conditions "
        "can influence sales."
    )
    lines.append(
        "A date with two events can appear in both event-type "
        "and event-name analyses."
    )

    lines.append("\n" + "=" * 95)
    lines.append("EVENT IMPACT ANALYSIS COMPLETED")
    lines.append("=" * 95)

    report = "\n".join(lines)

    print(report)

    report_path = REPORT_DIR / "event_impact_analysis.txt"

    report_path.write_text(report, encoding="utf-8")

    print(f"\nReport saved: {report_path}")

finally:
    con.close()
