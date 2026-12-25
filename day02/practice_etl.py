import requests;
import time;
from datetime import datetime;
import sqlite3;


now = datetime.now().strftime("%d-%m-%YT%H:%MZ")
print(now);
url = "https://api.coingecko.com/api/v3/coins/markets";
params = {
   "vs_currency": "usd", "per_page": 5, "page": 1
}
for attempt in range(4):
    response = requests.get(url,params=params);
    if response.status_code == 201:
        break;
    print('Got', response.status_code, " - waiting 10 secs...");
    time.sleep(10);

else:
    raise SystemExit(f"Gave up after 4 tries");
   

# rows = [];
# conn = sqlite3.connect("data/practice.db");

# conn.execute(
#     """
#     CREATE TABLE IF NOT EXISTS prices (
#         id TEXT, symbol TEXT, name TEXT, price REAL, ingested_at TEXT,
#         PRIMARY KEY (id, ingested_at)
#     )
# """
# )

# conn.executemany("INSERT OR IGNORE INTO prices VALUES (?,?,?,?,?)", rows)
# conn.commit()

# print("rows in table:", conn.execute("SELECT COUNT(*) FROM prices").fetchall())
# conn.close();