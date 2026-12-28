"""Reads BigQuery's own query history into <catalog>.catalog_usage.

Nobody fills this in and nobody can forget to: BigQuery records every job in
INFORMATION_SCHEMA.JOBS, including which tables each query touched. That gives
three things a human would otherwise have to supply, and supply badly:

  * WHAT TO DOCUMENT FIRST. An undocumented table queried forty times a week
    matters; one untouched for a year does not. Without this the gaps list is
    alphabetical, which is the same as random.
  * WHO THE OWNER PROBABLY IS. Whoever runs most of the queries either owns it
    or knows who does. A draft owner that is 70% right is far easier to correct
    than a blank box is to fill.
  * WHAT THE TABLE IS FOR. The filters and joins people always write are the
    best description of a table that exists, and nobody wrote them for that
    purpose.

Only SELECT counts. Pipelines reference the tables they maintain on every run,
so counting their statements measures the pipeline rather than the business.
A view's DDL referencing a table is a dependency, which is a useful signal and
a different one.

Caller identity in JOBS is an email address, so this is organisational data
about colleagues, not customer data. It stays inside BigQuery and never goes
to a model; draft.py takes only the aggregate counts from here.
"""
from __future__ import annotations

from datetime import datetime, timezone

from google.cloud import bigquery

from . import bq_write
from .config import Config

# JOBS keeps 180 days. Thirty is long enough to see a monthly report run and
# short enough that a table abandoned last quarter stops looking busy.
WINDOW_DAYS = 30

_SQL = """
SELECT
  t.dataset_id,
  t.table_id AS table_name,
  COUNT(DISTINCT j.job_id) AS queries,
  COUNT(DISTINCT j.user_email) AS distinct_callers,
  MAX(j.creation_time) AS last_queried_at
FROM `{project}`.`region-{region}`.INFORMATION_SCHEMA.JOBS AS j,
  UNNEST(j.referenced_tables) AS t
WHERE j.creation_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL {days} DAY)
  AND j.job_type = 'QUERY'
  AND j.state = 'DONE'
  AND j.error_result IS NULL
  -- SELECT only. A pipeline's INSERT, MERGE and CREATE VIEW all reference the
  -- tables they maintain, and at a client the pipeline runs far more statements
  -- than the analysts do. Count those and the ranking surfaces the tables the
  -- pipeline touches rather than the tables people use. Our own build and
  -- sample loader did exactly that here before this line existed.
  AND j.statement_type = 'SELECT'
  AND t.project_id = '{project}'
  AND t.dataset_id IN ({datasets})
GROUP BY dataset_id, table_name
"""


def collect(cfg: Config, bq: bigquery.Client | None = None) -> list[dict]:
    """One row per final table that has been queried in the window.

    Tables nobody has queried are absent rather than zero. The join in
    04_catalog.sql coalesces them to zero, so a table missing here reads as
    'never queried', which is exactly what it is.
    """
    bq = bq or bigquery.Client(project=cfg.project)
    datasets = ", ".join(f"'{d}'" for d in cfg.final_datasets)
    sql = _SQL.format(project=cfg.project, region=cfg.region.lower(),
                      days=WINDOW_DAYS, datasets=datasets)
    return [
        {
            "dataset_id": r["dataset_id"],
            "table_name": r["table_name"],
            "queries": int(r["queries"]),
            "distinct_callers": int(r["distinct_callers"]),
            "last_queried_at": r["last_queried_at"].isoformat() if r["last_queried_at"] else None,
        }
        for r in bq.query(sql).result()
    ]


def write(cfg: Config, rows: list[dict], bq: bigquery.Client | None = None) -> int:
    bq = bq or bigquery.Client(project=cfg.project)
    now = datetime.now(timezone.utc).isoformat()
    payload = [{**r, "collected_at": now} for r in rows]
    return bq_write.replace_rows(
        bq, f"{cfg.project}.{cfg.catalog_dataset}.catalog_usage", payload
    )
