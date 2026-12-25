## What the tool does and the exact command to run it

- It fetches the top 250 cryptocurrencies from CoinGecko and stores them in a SQLite database named `data/crypto.db`. 

- The command to run it is: `python crypto_etl.py`

## What is idempotency, and why does it matter in pipelines? (Hint: the key and INSERT OR IGNORE guarantee that re-running, for example after a crash or a mistaken double run, never produces duplicates, and duplicates would silently double-count money or users in reports.)

- Idempotency is the property of a system or operation that ensures that applying it multiple times has the same effect as applying it once. 
- In pipelines, idempotency is crucial because it ensures that if a pipeline fails and needs to be re-run, it will not produce duplicate or incorrect data.

## What is the difference between a pipeline and a workflow?

- A pipeline is a sequence of data processing steps that are executed in order, while a workflow is a collection of pipelines that are executed in a specific order.

## How retries work: which errors it retries, how long it waits, and when it gives up.

- It retries on 429 (Too Many Requests) and 5xx (Server Error) errors.
- It waits for the time specified in the "Retry-After" header if available, otherwise it waits for 10 seconds, then 20 seconds, then 40 seconds, up to a maximum of 90 seconds.
- It gives up after 3 retries.

## One thing you learned, and one thing that was harder than expected.

- I learned about idempotency and how it is important in data pipelines.
- I found it harder to understand the retry logic and how it works.