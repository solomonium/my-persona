"""query_db: run one SQL query on a SQLite file and print the result as a table.

Usage (run from the repo root):
    python day02/query_db.py data/crypto.db "SELECT COUNT(*) AS total_rows FROM coin_prices"
"""
import sqlite3
import sys

import pandas as pd

if len(sys.argv) != 3:
    sys.exit('Usage: python day02/query_db.py <database file> "<SQL query>"')

conn = sqlite3.connect(sys.argv[1])
try:
    print(pd.read_sql_query(sys.argv[2], conn).to_string(index=False))
finally:
    conn.close()