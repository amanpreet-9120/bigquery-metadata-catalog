"""Rebuilds the catalog end to end.

    python -m catalog.build --config config/catalog.json            # everything
    python -m catalog.build --config config/catalog.json --print-sql  # show the SQL, run nothing

Order: create tables, collect access and business context, then build catalog_tables,
catalog_columns and the joined catalog. Run it daily from Cloud Scheduler or a cron job;
the SQL steps alone can also run as BigQuery scheduled queries.
"""
from __future__ import annotations

import argparse
import sys

from . import sql_render
from .config import load


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", required=True)
    parser.add_argument("--print-sql", action="store_true", help="print the rendered SQL and stop")
    parser.add_argument("--skip-access", action="store_true")
    parser.add_argument("--skip-aspects", action="store_true")
    parser.add_argument("--skip-usage", action="store_true",
                    help="Skip the query-history read. Needs project-wide job metadata.")
    args = parser.parse_args(argv)
    cfg = load(args.config)

    files = sql_render.sql_files()
    if args.print_sql:
        for path in files:
            print(f"-- {path.name}\n{sql_render.render(path.read_text(), cfg)}\n")
        return 0

    from google.cloud import bigquery

    bq = bigquery.Client(project=cfg.project)

    def run(path):
        for stmt in sql_render.statements(sql_render.render(path.read_text(), cfg)):
            bq.query(stmt, location=cfg.region).result()
        print(f"ran {path.name}")

    run(files[0])  # setup
    if not args.skip_access:
        from . import collect_access
        print(f"access rows: {collect_access.write(cfg, collect_access.collect(cfg, bq), bq)}")
    if not args.skip_aspects:
        from . import collect_aspects
        print(f"business context rows: {collect_aspects.write(cfg, collect_aspects.collect(cfg, bq), bq)}")
    if not args.skip_usage:
        from . import usage
        rows = usage.collect(cfg, bq)
        print(f"usage rows: {usage.write(cfg, rows, bq)} "
              f"(tables queried in the last {usage.WINDOW_DAYS} days)")
    for path in files[1:]:
        run(path)
    gaps = list(bq.query(
        f"SELECT COUNT(*) AS n FROM `{cfg.project}.{cfg.catalog_dataset}.catalog_gaps`",
        location=cfg.region,
    ).result())[0].n
    print(f"catalog built; open gaps: {gaps}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
