"""crypto_etl: fetch top coins from CoinGecko and load price snapshots into SQLite.

Extract   -> call the CoinGecko /coins/markets endpoint (pages of 100 coins)
Transform -> keep 7 fields and add an ingested_at timestamp (UTC, rounded to the minute)
Load      -> INSERT OR IGNORE into the table coin_prices, so running twice never duplicates rows

Usage (run from the repo root):
    python day02/crypto_etl.py --dry-run --top 10
    python day02/crypto_etl.py
    python day02/crypto_etl.py --top 50 --db data/crypto.db
"""
import math
import os
import sqlite3
import time
from datetime import datetime, timezone

import click
import requests

API_URL = "https://api.coingecko.com/api/v3/coins/markets"
PER_PAGE = 100
MAX_RETRIES = 3
COLUMNS = [
    "id", "symbol", "name", "current_price", "market_cap",
    "total_volume", "price_change_percentage_24h",
]

CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS coin_prices (
    id                          TEXT NOT NULL,
    symbol                      TEXT,
    name                        TEXT,
    current_price               REAL,
    market_cap                  REAL,
    total_volume                REAL,
    price_change_percentage_24h REAL,
    ingested_at                 TEXT NOT NULL,
    PRIMARY KEY (id, ingested_at)
)
"""

INSERT = """
INSERT OR IGNORE INTO coin_prices
    (id, symbol, name, current_price, market_cap, total_volume,
     price_change_percentage_24h, ingested_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""


# ---------- EXTRACT ----------
def wait_time(response, attempt):
    """How many seconds to wait after a rate-limit (429) or server error."""
    header = response.headers.get("Retry-After", "")
    if header.isdigit():
        return int(header)
    return min(10 * 2 ** attempt, 90)  # 10s, 20s, 40s ...


def fetch_page(page, api_key=None):
    """Download one page of coins. Retries up to MAX_RETRIES times on 429 and 5xx errors."""
    headers = {"accept": "application/json"}
    if api_key:
        headers["x-cg-demo-api-key"] = api_key
    params = {"vs_currency": "usd", "order": "market_cap_desc", "per_page": PER_PAGE, "page": page}

    response = None
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = requests.get(API_URL, params=params, headers=headers, timeout=30)
        except requests.RequestException as err:
            raise click.ClickException(f"Could not reach CoinGecko. Check your internet connection. ({err})")

        if response.status_code == 200:
            return response.json()

        retryable = response.status_code == 429 or response.status_code >= 500
        if not retryable:
            raise click.ClickException(f"CoinGecko returned HTTP {response.status_code}: {response.text[:200]}")
        if attempt == MAX_RETRIES:
            break

        pause = wait_time(response, attempt)
        click.echo(f"  HTTP {response.status_code} on page {page}. Waiting {pause}s, then retry {attempt + 1} of {MAX_RETRIES}...")
        time.sleep(pause)

    raise click.ClickException(
        f"CoinGecko still answered HTTP {response.status_code} after {MAX_RETRIES} retries. "
        "Wait a few minutes and run again."
    )


def extract(top, api_key, pause):
    """Fetch enough pages to cover the top N coins."""
    pages = math.ceil(top / PER_PAGE)
    coins = []
    for page in range(1, pages + 1):
        click.echo(f"Fetching page {page} of {pages}...")
        coins.extend(fetch_page(page, api_key))
        if page < pages:
            time.sleep(pause)  # be polite: do not hit the API too fast
    return coins[:top]


# ---------- TRANSFORM ----------
def transform(coins, ingested_at):
    """Keep the 7 fields we want and add the snapshot time.

    Returns (rows, repeated). `repeated` counts coins that came back twice because the
    rankings moved between two page requests.
    """
    rows, seen, repeated = [], set(), 0
    for coin in coins:
        coin_id = coin.get("id")
        if not coin_id:
            continue  # a row without an id is useless
        if coin_id in seen:
            repeated += 1  # the same coin was on two pages
            continue
        seen.add(coin_id)
        rows.append(tuple(coin.get(name) for name in COLUMNS) + (ingested_at,))
    return rows, repeated


# ---------- LOAD ----------
def load(rows, db_path):
    """Write rows to SQLite. Returns (rows_inserted, total_rows_in_table)."""
    folder = os.path.dirname(db_path)
    if folder:
        os.makedirs(folder, exist_ok=True)

    conn = sqlite3.connect(db_path)
    try:
        conn.execute(CREATE_TABLE)
        before = conn.total_changes
        conn.executemany(INSERT, rows)
        conn.commit()
        inserted = conn.total_changes - before
        total = conn.execute("SELECT COUNT(*) FROM coin_prices").fetchone()[0]
    finally:
        conn.close()
    return inserted, total


@click.command()
@click.option("--dry-run", is_flag=True, help="Fetch and transform, but do not write to the database.")
@click.option("--top", default=250, show_default=True, type=click.IntRange(1, 1000),
              help="How many of the top coins (by market cap) to fetch.")
@click.option("--db", "db_path", default="data/crypto.db", show_default=True, help="SQLite file to write to.")
@click.option("--pause", default=3.0, show_default=True, help="Seconds to wait between page requests.")
def main(dry_run, top, db_path, pause):
    """Fetch crypto prices from CoinGecko and store a snapshot in SQLite."""
    api_key = os.environ.get("COINGECKO_DEMO_KEY")  # optional free key, raises rate limits
    ingested_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")  # rounded to the minute

    coins = extract(top, api_key, pause)
    rows, repeated = transform(coins, ingested_at)
    if repeated:
        click.echo(f"Note: {repeated} coin(s) appeared on two pages because rankings moved between requests. Kept one copy.")

    if dry_run:
        click.echo(f"\nDry run: fetched and transformed {len(rows)} rows. Nothing was written. First 3 rows:")
        for row in rows[:3]:
            click.echo(f"  {row[0]:<14} price={row[3]}  24h change={row[6]}")
        return

    inserted, total = load(rows, db_path)
    click.echo(f"Loaded {inserted} new rows ({len(rows) - inserted} duplicates ignored). "
               f"Total rows in coin_prices: {total:,}")


if __name__ == "__main__":
    main()