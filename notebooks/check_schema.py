
import duckdb

con = duckdb.connect()

result = con.execute("""
    DESCRIBE
    SELECT *
    FROM read_parquet(
        'data/processed/sales_price_integrated/sales_price_2012.parquet'
    )
""").fetchall()

print("\n========== DATASET SCHEMA ==========\n")

for column in result:
    print(f"Column: {column[0]:25} Type: {column[1]}")

con.close()
