import duckdb
import pandas
import pyarrow
import psycopg2
conn = psycopg2.connect(host="localhost", user="postgres",
password="password", dbname="warehouse")
print("Postgres connection OK")
conn.close()
print("DuckDB says:", duckdb.sql("SELECT 42 AS answer").fetchall())
print("pandas", pandas.__version__, "| pyarrow", pyarrow.__version__)