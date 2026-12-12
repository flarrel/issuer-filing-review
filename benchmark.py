"""Run fixed value, passage retrieval, and unsupported-request checks."""

import json
from contextlib import closing

from filings import DATA
from review import Search, connect, facts


DEVELOPMENT = {
    "value": [
        ("revenue", 2021, None, 143210, 209),
        ("profit", 2022, None, 27720, 218),
        ("operating_cash", 2023, None, 60581, 245),
        ("operating_profit", 2023, "2025-01-01", 44485, 209),
    ],
    "passage": [
        ("drop cable componentization and depreciation", 112),
        ("Telin regional submarine cable landing points", 76),
        ("government broadband coverage targets", 150),
        ("digital infrastructure segment tower operations", 72),
        ("US GAAP caution about forward looking statements", 24),
        ("5G deployment requires significant capital expenditures", 35),
        ("independent registered public accounting firm report", 234),
        ("bank indonesia end of year monetary policy rate", 42),
    ],
    "unsupported": [
        ("revenue", 2017, None), ("employee_count", 2025, None),
        ("operating_profit", 2024, "2024-04-01"), ("fiscal_forecast", 2026, None),
    ],
}
TEST = {
    "value": [
        ("operating_profit", 2024, "2025-12-31", 43009, 218),
        ("operating_profit", 2024, None, 41471, 241),
        ("profit", 2025, None, 23968, 241),
        ("revenue", 2025, None, 146742, 241),
        ("operating_cash", 2025, None, 63842, 245),
        ("profit_before_tax", 2023, "2024-06-01", 40855, 209),
        ("depreciation", 2024, None, -34134, 241),
        ("profit", 2023, None, 30694, 241),
    ],
    "passage": [
        ("were the older results adjusted retroactively for last-mile assets", 112),
        ("prior financial statements should no longer be relied upon", 146),
        ("regulatory uncertainty around cyber resilience", 47),
        ("Singapore facility disposal in 2024", 78),
        ("subscriber television enterprise Mobile Service Access Node definition", 17),
        ("renewal of building rights for another three decades", 108),
        ("cash generated from operations and customer receipts", 245),
        ("operating results risks streamlining corporate structure synergies", 52),
    ],
    "unsupported": [
        ("revenue", 2026, None), ("dividend", 2024, None),
        ("operating_cash", 2025, "2026-05-14"), ("market_price", 2025, None),
        ("profit", 2023, "2024-03-31"), ("subscriber_count", 2025, None),
        ("revenue", 2020, None), ("depreciation", 2030, None),
    ],
}


def evaluate(connection, index, examples):
    counts = {"value": 0, "unsupported": 0, "keyword": 0, "tfidf": 0}
    misses = {"keyword": [], "tfidf": []}
    for metric, year, cutoff, expected, page in examples["value"]:
        rows = facts(connection, metric, year, cutoff)
        if rows:
            latest = rows[-1]
            counts["value"] += (latest["value"], latest["page"], latest["unit"]) == (expected, page, "IDR billion")
    for metric, year, cutoff in examples["unsupported"]:
        counts["unsupported"] += not facts(connection, metric, year, cutoff)
    for query, expected in examples["passage"]:
        for method in misses:
            ranks = [row["page"] for row in index.rank(connection, query, method, "2025")]
            if expected in ranks:
                counts[method] += 1
            else:
                misses[method].append({"query": query, "expected": expected, "returned": ranks})
    return {"hits": counts, "misses": misses}


if __name__ == "__main__":
    with closing(connect(DATA / "review.sqlite")) as db:
        index = Search(db)
        dev = evaluate(db, index, DEVELOPMENT)
        held_out = evaluate(db, index, TEST)
    default = "tfidf" if dev["hits"]["tfidf"] > dev["hits"]["keyword"] else "keyword"
    print(json.dumps({"development": dev, "default": default, "held_out": held_out}, indent=2))
    for outcome, task in ((dev, DEVELOPMENT), (held_out, TEST)):
        for name in ("value", "unsupported"):
            if outcome["hits"][name] != len(task[name]):
                raise SystemExit(f"{name} check failed")
