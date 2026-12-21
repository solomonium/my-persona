"""csv2parquet: convert a CSV file to Parquet and report size and speed.

Usage (run from the repo root):
    python day01/csv2parquet.py data/yellow_tripdata_2024-01.csv data/trips.parquet
    python day01/csv2parquet.py data/yellow_tripdata_2024-01.csv data/trips.parquet --compression zstd
"""
import os
import time

import click
import duckdb
import pyarrow as pa
import pyarrow.csv as pacsv
import pyarrow.parquet as pq

CHUNK_THRESHOLD_BYTES = 100 * 1024 * 1024  # files bigger than 500 MB are read in chunks
BLOCK_SIZE = 64 * 1024 * 1024              # when chunking, read 64 MB of CSV at a time


def mb(num_bytes):
    """Bytes -> megabytes."""
    return num_bytes / (1024 * 1024)


def convert(csv_path, parquet_path, compression="snappy"):
    """Convert one CSV file to one Parquet file. Returns the seconds it took."""
    codec = None if compression == "none" else compression
    start = time.time()

    try:
        if os.path.getsize(csv_path) <= CHUNK_THRESHOLD_BYTES:
            # Small enough: read everything at once, then write.
            table = pacsv.read_csv(csv_path)
            pq.write_table(table, parquet_path, compression=codec)
        else:
            # Big file: read a block at a time so we never hold the whole CSV in memory.
            reader = pacsv.open_csv(
                csv_path, read_options=pacsv.ReadOptions(block_size=BLOCK_SIZE)
            )
            writer = pq.ParquetWriter(parquet_path, reader.schema, compression=codec)
            try:
                for batch in reader:
                    writer.write_table(pa.Table.from_batches([batch]))
            finally:
                writer.close()
    except pa.ArrowInvalid as err:
        raise click.ClickException(
            f"Could not convert the CSV. A column changed type partway through the file. Details: {err}"
        )

    return time.time() - start


def first_numeric_column(parquet_path):
    """Find a number column, so we can time a simple AVG() query on it."""
    for field in pq.read_schema(parquet_path):
        if pa.types.is_integer(field.type) or pa.types.is_floating(field.type):
            return field.name
    raise click.ClickException("No numeric column found to run the timing query on.")


def time_query(source_sql, column):
    """Time how long DuckDB needs to compute AVG(column) from a file."""
    start = time.time()
    duckdb.sql(f'SELECT AVG("{column}") FROM {source_sql}').fetchall()
    return time.time() - start


@click.command()
@click.argument("csv_path", type=click.Path(exists=True, dir_okay=False))
@click.argument("parquet_path", type=click.Path(dir_okay=False))
@click.option(
    "--compression",
    type=click.Choice(["snappy", "zstd", "gzip", "none"]),
    default="snappy",
    show_default=True,
    help="How to compress the Parquet file.",
)
def main(csv_path, parquet_path, compression):
    """Convert CSV_PATH into the Parquet file PARQUET_PATH."""
    csv_size = os.path.getsize(csv_path)

    write_seconds = convert(csv_path, parquet_path, compression)
    parquet_size = os.path.getsize(parquet_path)

    column = first_numeric_column(parquet_path)
    read_csv_seconds = time_query(f"read_csv('{csv_path}')", column)
    read_parquet_seconds = time_query(f"read_parquet('{parquet_path}')", column)

    print(f"Input:   {mb(csv_size):,.0f} MB CSV")
    print(f"Output:  {mb(parquet_size):,.0f} MB Parquet ({compression})")
    print(f"Ratio:   {csv_size / parquet_size:.1f}x smaller")
    print(f"Write:   {write_seconds:.1f}s")
    print(f"Read CSV:     {read_csv_seconds:.1f}s  (DuckDB AVG of '{column}')")
    print(f"Read Parquet: {read_parquet_seconds:.1f}s  (same query)")


if __name__ == "__main__":
    main()