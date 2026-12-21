"""inspect_parquet: show the columns, types, row count and a few rows of a Parquet file."""
import sys

import duckdb

if len(sys.argv) < 2:
    sys.exit("Usage: python day01/inspect_parquet.py <file.parquet>")

source = f"read_parquet('{sys.argv[1]}')"

print("COLUMNS AND TYPES")
print(duckdb.sql(f"DESCRIBE SELECT * FROM {source}"))
print("ROW COUNT")
print(duckdb.sql(f"SELECT COUNT(*) AS rows FROM {source}"))
print("FIRST 5 ROWS")
print(duckdb.sql(f"SELECT * FROM {source} LIMIT 5"))