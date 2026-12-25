"""dq: run data quality checks that are described in a YAML file.

Usage (run from the repo root):
    python day02/dq.py day02/checks/coin_prices.yml

Exit codes:
    0  no critical failure (warnings are allowed)
    1  at least one critical check failed
    2  the YAML file itself is wrong (unknown check type, missing field, bad column name...)
"""
import re
import sqlite3
import sys

import pandas as pd
import yaml

SEVERITIES = ("critical", "warning")
SAMPLE_SIZE = 5
IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

# which fields each check type must have in the YAML file
REQUIRED = {
    "not_null": ["column"],
    "unique": [],  # needs either "column" or "columns"
    "in_set": ["column", "values"],
    "range": ["column"],  # needs min and/or max
    "regex_match": ["column", "pattern"],
    "row_count_min": ["value"],
}


class ConfigError(Exception):
    """Raised when the YAML file is not valid."""


# ---------- reading and validating the YAML ----------
def validate(config):
    if not isinstance(config, dict):
        raise ConfigError("The YAML file must contain a mapping with 'source' and 'checks'.")
    source = config.get("source")
    if not isinstance(source, dict):
        raise ConfigError("Missing 'source' section.")
    kind = source.get("type")
    needed = {"sqlite": ["path", "table"], "parquet": ["path"], "csv": ["path"]}
    if kind not in needed:
        raise ConfigError(f"source type must be one of {sorted(needed)}, not {kind!r}.")
    for key in needed[kind]:
        if key not in source:
            raise ConfigError(f"source is missing '{key}'.")
    if kind == "sqlite" and not IDENTIFIER.match(str(source["table"])):
        raise ConfigError(f"Table name {source['table']!r} is not a plain table name.")

    checks = config.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ConfigError("'checks' must be a non-empty list.")

    for number, check in enumerate(checks, start=1):
        where = f"check #{number}"
        kind = check.get("type")
        if kind not in REQUIRED:
            raise ConfigError(f"{where}: unknown type {kind!r}. Use one of {sorted(REQUIRED)}.")
        for key in REQUIRED[kind]:
            if key not in check:
                raise ConfigError(f"{where} ({kind}): missing '{key}'.")
        if kind == "unique" and "column" not in check and "columns" not in check:
            raise ConfigError(f"{where} (unique): needs 'column' or 'columns'.")
        if kind == "range" and "min" not in check and "max" not in check:
            raise ConfigError(f"{where} (range): needs 'min' and/or 'max'.")
        if kind == "in_set" and not isinstance(check["values"], list):
            raise ConfigError(f"{where} (in_set): 'values' must be a list.")
        if kind == "row_count_min" and not isinstance(check["value"], int):
            raise ConfigError(f"{where} (row_count_min): 'value' must be a whole number.")
        if kind == "regex_match":
            try:
                re.compile(check["pattern"])
            except re.error as err:
                raise ConfigError(f"{where} (regex_match): bad pattern ({err}).")
        severity = check.get("severity", "critical")
        if severity not in SEVERITIES:
            raise ConfigError(f"{where}: severity must be 'critical' or 'warning', not {severity!r}.")
    return config


def load_dataset(source):
    kind = source["type"]
    if kind == "sqlite":
        conn = sqlite3.connect(source["path"])
        try:
            return pd.read_sql_query(f'SELECT * FROM "{source["table"]}"', conn)
        finally:
            conn.close()
    if kind == "parquet":
        return pd.read_parquet(source["path"])
    return pd.read_csv(source["path"])


def columns_used(check):
    if "columns" in check:
        return list(check["columns"])
    if "column" in check:
        return [check["column"]]
    return []


# ---------- the six checks. Each returns (failures, sample, detail) ----------
def check_not_null(df, c):
    mask = df[c["column"]].isna()
    return int(mask.sum()), [f"row {i}" for i in df.index[mask][:SAMPLE_SIZE]], None


def check_unique(df, c):
    cols = columns_used(c)
    mask = df.duplicated(subset=cols, keep=False)
    keys = df.loc[mask, cols].drop_duplicates().head(SAMPLE_SIZE)
    sample = [" / ".join(str(v) for v in row) for row in keys.itertuples(index=False)]
    return int(mask.sum()), sample, None


def check_in_set(df, c):
    values = df[c["column"]].dropna()
    bad = values[~values.isin(c["values"])]
    return len(bad), [str(v) for v in pd.unique(bad)[:SAMPLE_SIZE]], None


def check_range(df, c):
    original = df[c["column"]]
    numbers = pd.to_numeric(original, errors="coerce")
    outside = numbers.isna()  # text that is not a number counts as a failure
    if "min" in c:
        outside |= numbers < c["min"]
    if "max" in c:
        outside |= numbers > c["max"]
    bad = original.notna() & outside
    return int(bad.sum()), [str(v) for v in original[bad].head(SAMPLE_SIZE)], None


def check_regex_match(df, c):
    values = df[c["column"]].dropna().astype(str)
    bad = values[~values.str.match(c["pattern"])]
    return len(bad), [str(v) for v in pd.unique(bad)[:SAMPLE_SIZE]], None


def check_row_count_min(df, c):
    rows, minimum = len(df), c["value"]
    if rows >= minimum:
        return 0, [], f"passed ({rows} >= {minimum})"
    return 1, [], f"failed ({rows} < {minimum})"


CHECKS = {
    "not_null": check_not_null,
    "unique": check_unique,
    "in_set": check_in_set,
    "range": check_range,
    "regex_match": check_regex_match,
    "row_count_min": check_row_count_min,
}


def run(config):
    df = load_dataset(config["source"])
    results = []
    for check in config["checks"]:
        for col in columns_used(check):
            if col not in df.columns:
                raise ConfigError(f"column {col!r} not found. Columns available: {', '.join(df.columns)}")
        failures, sample, detail = CHECKS[check["type"]](df, check)
        results.append({
            "name": ", ".join(columns_used(check)) or "row count",
            "type": check["type"],
            "severity": check.get("severity", "critical"),
            "failures": failures,
            "sample": sample,
            "detail": detail,
        })
    return len(df), results


def report(name, total_rows, results):
    """Print the report and return the exit code."""
    print(f"Data Quality Report - {name}")
    print(f"Total rows checked: {total_rows:,}\n")

    warnings = criticals = 0
    for r in results:
        if r["failures"] == 0:
            tag = "[PASS]"
        elif r["severity"] == "critical":
            tag, criticals = "[FAIL]", criticals + 1
        else:
            tag, warnings = "[WARN]", warnings + 1

        if r["detail"]:
            text = r["detail"]
        else:
            word = "failure" if r["failures"] == 1 else "failures"
            text = f"{r['failures']:,} {word}"
        suffix = f"  [{r['severity']}]" if r["failures"] else ""
        print(f"{tag} {r['name']:<28} {r['type']:<14} {text}{suffix}")
        if r["failures"] and r["sample"]:
            print(f"       Sample failing values: {', '.join(r['sample'])}")

    print(f"\nResult: {warnings} warning(s), {criticals} critical failure(s)")
    return 1 if criticals else 0


def main():
    if len(sys.argv) != 2:
        sys.exit("Usage: python day02/dq.py <checks file.yml>")
    try:
        with open(sys.argv[1], encoding="utf-8") as f:
            config = validate(yaml.safe_load(f))
        total_rows, results = run(config)
    except FileNotFoundError as err:
        print(f"File not found: {err.filename}")
        sys.exit(2)
    except (ConfigError, yaml.YAMLError) as err:
        print(f"Config error: {err}")
        sys.exit(2)

    code = report(config.get("dataset", sys.argv[1]), total_rows, results)
    print(f"Exit code: {code}")
    sys.exit(code)


if __name__ == "__main__":
    main()