"""Runs a handful of realistic queries so the project has a query history to read.

A six-hour-old project has no history, and usage.py reading an empty JOBS table
proves nothing. These are the queries an analyst at the invented events company
would actually run, repeated at different weights so the ranking has something
to rank.

    python -m scripts.seed_queries --config config/catalog.json

Cost: each query scans a few kilobytes, billed at the 10 MB per-table minimum,
so the whole run is far inside the free monthly terabyte.
"""
from __future__ import annotations

import argparse

from google.cloud import bigquery

from catalog.config import load

# (times to run, sql). The weights are the point: bookings and customers are
# what people actually use, so they must come out on top of the gaps queue.
QUERIES = [
    (6, "SELECT venue_city, COUNT(*) AS events FROM `{p}.sales_final.bookings` "
        "WHERE status = 'confirmed' GROUP BY venue_city ORDER BY events DESC"),
    (5, "SELECT c.country, SUM(b.contract_value) AS signed "
        "FROM `{p}.sales_final.bookings` b "
        "JOIN `{p}.sales_final.customers` c USING (customer_id) "
        "WHERE b.status != 'cancelled' GROUP BY c.country"),
    (4, "SELECT DATE_TRUNC(event_date, MONTH) AS m, COUNT(*) AS events "
        "FROM `{p}.sales_final.bookings` GROUP BY m ORDER BY m"),
    (3, "SELECT vendor_name, SUM(amount) AS paid FROM `{p}.ops_final.vendor_payments` "
        "GROUP BY vendor_name ORDER BY paid DESC"),
    (2, "SELECT channel, SUM(spend) AS spend FROM `{p}.marketing_final.ad_spend` "
        "JOIN `{p}.marketing_final.campaigns` USING (campaign_id) GROUP BY channel"),
    (1, "SELECT * FROM `{p}.ops_final.venues` LIMIT 10"),
]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="config/catalog.json")
    args = ap.parse_args(argv)
    cfg = load(args.config)
    bq = bigquery.Client(project=cfg.project)

    total = 0
    for times, sql in QUERIES:
        rendered = sql.format(p=cfg.project)
        for _ in range(times):
            bq.query(rendered, location=cfg.region).result()
            total += 1
        print(f"ran {times}x  {rendered[:64]}...")
    print(f"\n{total} queries. Rebuild the catalog to see them in the gaps order.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
