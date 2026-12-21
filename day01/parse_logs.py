"""parse_logs: turn raw web-server log lines into a clean Parquet file.

Good lines  -> OUTPUT_DIR/clean.parquet  (typed columns)
Bad lines   -> OUTPUT_DIR/errors.txt     (line number, reason, original text)

Usage (run from the repo root):
    python day01/parse_logs.py data/NASA_access_log_Jul95.gz out/
"""
import gzip
import os
import re
import time
from datetime import datetime, timezone

import click
import pyarrow as pa
import pyarrow.parquet as pq

# Example line:
# 199.72.81.55 - - [01/Jul/1995:00:00:01 -0400] "GET /history/apollo/ HTTP/1.0" 200 6245
LOG_PATTERN = re.compile(
    r"^(?P<ip>\S+) \S+ \S+ "                          # host, then two unused fields
    r"\[(?P<timestamp>[^\]]+)\] "                     # [01/Jul/1995:00:00:01 -0400]
    r'"(?P<method>[A-Z]+) (?P<path>\S+)(?: HTTP/[\d.]+)?" '  # "GET /path HTTP/1.0"
    r"(?P<status>\d{3}) "                             # 200
    r"(?P<bytes>\d+|-)$"                              # 6245, or - when there is no body
)
TIME_FORMAT = "%d/%b/%Y:%H:%M:%S %z"
CHUNK_ROWS = 100_000

SCHEMA = pa.schema(
    [
        ("ip", pa.string()),
        ("timestamp", pa.timestamp("us", tz="UTC")),
        ("method", pa.string()),
        ("path", pa.string()),
        ("status", pa.int16()),
        ("bytes", pa.int64()),
    ]
)


def open_log(path):
    """Open a plain or .gz log file as text. Bad bytes become a replacement character."""
    if path.endswith(".gz"):
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, "r", encoding="utf-8", errors="replace")


def parse_line(line):
    """Return (row_dict, None) if the line is good, or (None, reason) if it is bad."""
    line = line.rstrip("\r\n")
    if not line.strip():
        return None, "empty line"

    match = LOG_PATTERN.match(line)
    if not match:
        return None, "does not match the log format"

    try:
        when = datetime.strptime(match["timestamp"], TIME_FORMAT).astimezone(timezone.utc)
    except ValueError:
        return None, f"bad timestamp: {match['timestamp']}"

    raw_bytes = match["bytes"]
    row = {
        "ip": match["ip"],
        "timestamp": when,
        "method": match["method"],
        "path": match["path"],
        "status": int(match["status"]),
        "bytes": None if raw_bytes == "-" else int(raw_bytes),
    }
    return row, None


def write_chunk(writer, rows):
    """Write a list of row dicts to the Parquet file as one batch."""
    columns = {name: [row[name] for row in rows] for name in SCHEMA.names}
    writer.write_table(pa.Table.from_pydict(columns, schema=SCHEMA))


def mb(num_bytes):
    return num_bytes / (1024 * 1024)


@click.command()
@click.argument("log_path", type=click.Path(exists=True, dir_okay=False))
@click.argument("output_dir", type=click.Path(file_okay=False))
def main(log_path, output_dir):
    """Parse LOG_PATH. Write clean.parquet and errors.txt into OUTPUT_DIR."""
    os.makedirs(output_dir, exist_ok=True)
    clean_path = os.path.join(output_dir, "clean.parquet")
    errors_path = os.path.join(output_dir, "errors.txt")

    total = good = bad = 0
    rows = []
    start = time.time()

    writer = pq.ParquetWriter(clean_path, SCHEMA, compression="snappy")
    try:
        with open_log(log_path) as log_file, open(errors_path, "w", encoding="utf-8") as errors_file:
            for line_number, line in enumerate(log_file, start=1):
                total += 1
                row, reason = parse_line(line)
                if row is None:
                    bad += 1
                    errors_file.write(f"{line_number}\t{reason}\t{line.rstrip()}\n")
                    continue
                good += 1
                rows.append(row)
                if len(rows) >= CHUNK_ROWS:
                    write_chunk(writer, rows)
                    rows = []
        if rows:
            write_chunk(writer, rows)
    finally:
        writer.close()

    seconds = time.time() - start
    print(f"Total lines: {total:,}")
    print(f"Parsed:      {good:,} ({good / max(total, 1):.2%})")
    print(f"Failed:      {bad:,} ({bad / max(total, 1):.2%})")
    print(
        f"Output:      clean.parquet ({mb(os.path.getsize(clean_path)):.1f} MB), "
        f"errors.txt ({os.path.getsize(errors_path) / 1024:.0f} KB)"
    )
    print(f"Time:        {seconds:.1f}s")
    if total and good / total < 0.99:
        print("Warning: fewer than 99% of lines parsed. Open errors.txt and check why.")


if __name__ == "__main__":
    main()