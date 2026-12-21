# csv2parquet

A command-line tool that converts a CSV file to Parquet and reports size and speed.

## How to run
python day01/csv2parquet.py data/yellow_tripdata_2024-01.csv data/trips.parquet --compression zstd
(Options: snappy, zstd, gzip, none)

## What is columnar storage?
A CSV file stores data row by row, as plain text: one full line for each taxi trip, with every column written out one after another. Parquet stores data column by column instead, so all the values of one column (for example, all the VendorID values) sit together and are compressed together. When a question needs only one column, like the average of VendorID, Parquet can read just that column and skip the rest. A CSV has to read and decode every column of every row to find it, which is why Parquet answered the same question in 0.1 seconds or less, against 0.9 to 1.3 seconds for the CSV.

## Results (NYC Taxi, January 2024, 285 MB CSV)

| Format | Size | Smaller than CSV | Write time |
|---|---|---|---|
| CSV (starting file) | 285 MB | 1.0x | - |
| Parquet, no compression | 75 MB | 3.8x | 2.8s |
| Parquet, snappy | 54 MB | 5.3x | 4.5s |
| Parquet, zstd | 41 MB | 6.9x | 3.3s |
| Parquet, gzip | 42 MB | 6.9x | 9.1s |

Reading one column with DuckDB took 0.9 to 1.3 seconds from the CSV and 0.0 to 0.1 seconds from every Parquet file. These timings come from single runs on a small file, so they are too rough to rank the compression options against each other, and the CSV time changed between runs even though the file did not.

## What I learned
Compression matters, but the choice of format matters more. Parquet with no compression was already 3.8x smaller than the CSV, and zstd was the best all-round option: the smallest file, and almost as fast to write as no compression. gzip took about three times longer to write than zstd and gave no size benefit.

## What was harder than expected
Getting set up and running the tools correctly took longer than the code itself. My first download command broke across two lines, so curl saved a 111-byte "Access Denied" message instead of the taxi file. I also ran a script from inside the `data` folder instead of the repo root, and one script was saved empty, so it ran without printing anything. I learned to check file sizes with `ls -lh` and to read the end of my terminal prompt to see which folder I'm in.

---

# parse_logs: web server log parser

Turns raw web-server log lines into a clean, typed Parquet file. Lines that can't be parsed are saved to a separate file with the reason, never silently dropped.

## How to run
python day01/parse_logs.py data/NASA_access_log_Jul95.gz out/

It reads plain or .gz logs and writes two files into `out/`: `clean.parquet` (good rows) and `errors.txt` (line number, reason, original text).

## The data
NASA Kennedy Space Center web server log for July 1995 (about 1.9 million requests). Each line looks like:

199.72.81.55 - - [01/Jul/1995:00:00:01 -0400] "GET /history/apollo/ HTTP/1.0" 200 6245

## The regex and why each part is there

| Part of the line | Stored as | Regex piece |
|---|---|---|
| 199.72.81.55 | ip | `\S+` (one or more non-space characters) |
| - - | ignored | two unused fields (identity and user) |
| 01/Jul/1995:00:00:01 -0400 | timestamp (UTC) | `[^\]]+` (anything except a closing bracket, between `[` and `]`) |
| GET | method | `[A-Z]+` |
| /history/apollo/ | path | `\S+` |
| HTTP/1.0 | not stored | `(?: HTTP/[\d.]+)?` (optional) |
| 200 | status | `\d{3}` (exactly three digits) |
| 6245 | bytes | `\d+\|-` (digits, or a dash when nothing was sent) |

The pattern starts with `^` and ends with `$`, so the whole line must match. This stops half-valid broken lines from slipping through. A dash in the bytes field is stored as an empty value (null) instead of 0, because "nothing sent" is different from "zero bytes sent". Timestamps are converted to UTC so every row uses the same timezone.

## Results

| Measure | Value |
|---|---|
| Total lines | 1,891,715 |
| Parsed | 1,889,624 (99.89%) |
| Failed | 2,091 (0.11%) |
| clean.parquet | 21.1 MB |
| errors.txt | 331 KB |
| Time | 49.2 seconds |

Reasons the bad lines failed: 2091 does not match the log format

Example of a bad line: [paste one line from `head -n 5 out/errors.txt`]

## Schema on read vs schema on write
The raw log file has no structure stored with it. It is just text, and the meaning of each part only exists when a program reads it with a pattern. That is schema on read: structure is decided when you read the data. In my Parquet output, every column has a fixed type (timestamp, small integer, big integer) that is checked as the data is written, and a row that doesn't fit is rejected. That is schema on write: structure is enforced when you save the data. I would prefer schema on read for raw data I don't understand yet, and schema on write for data analysts will query every day.

## What I learned
Bad data is normal in real logs, so the pipeline has to expect it. Sending bad lines to a separate file with a reason made it possible to trust the 99.89% figure and to see exactly what was lost. Also, writing the output in batches of 100,000 rows meant memory stayed small for a log with almost 1.9 million lines.

## What was harder than expected
Understanding the regex was harder than expected because of the spaces in the data.

## Something interesting in the data
Out of the 1,889,624 successfully parsed requests, 1,485,867 (78.6%) were successful (200), 113,676 (6.0%) were redirected (304), and 9,474 (0.5%) failed (404).

---

## Key ideas from Day 1

### Why is Parquet faster than CSV when I only need one column?
Parquet stores each column together, so a question about one column reads only that column's data and skips everything else in the file. A CSV stores whole rows as text, so the computer has to read every column of every row just to find the one it needs. In my test, DuckDB took roughly 1 second to average one column from the 285 MB CSV, and almost no time from the Parquet file, because it only had to read one column.

### Why do we save bad lines to a separate file instead of deleting them?
Bad lines are kept with the reason they failed, so no data is silently lost. This lets me explain any difference in totals (1,889,624 parsed + 2,091 failed = 1,891,715 total lines), investigate why lines fail, fix the parser, and notice when the source data suddenly changes. In my run, the failed lines showed two patterns: a stray letter in the protocol text (`HTTP/V1.0`) and extra spaces before `HTTP/1.0`.

### What are extract, transform, and load?
- **Extract:** getting raw data from where it lives (here, reading the log file).
- **Transform:** cleaning and reshaping the data: fixing types (text to real timestamps and numbers), splitting each line into fields, converting times to UTC, and setting aside rows that don't fit.
- **Load:** saving the finished data somewhere that people and tools, technical and non-technical, can use it (here, `clean.parquet`).

My log parser is mainly the **transform** step.