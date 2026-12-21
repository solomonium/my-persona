"""make_csv: turn the taxi Parquet file into a CSV, so we have a CSV to convert back."""
import sys
import time

import duckdb

src = sys.argv[1] if len(sys.argv) > 1 else "data/yellow_tripdata_2024-01.parquet"
dst = sys.argv[2] if len(sys.argv) > 2 else "data/yellow_tripdata_2024-01.csv"

start = time.time()
duckdb.sql(f"COPY (SELECT * FROM read_parquet('{src}')) TO '{dst}' (HEADER, DELIMITER ',')")
print(f"Wrote {dst} in {time.time() - start:.1f}s")