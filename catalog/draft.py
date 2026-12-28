"""Assembles the evidence for drafting a table's business context, and nothing more.

Filling a blank form is the step that does not happen. Correcting a draft takes
about thirty seconds, so the way to raise the fill rate is to never show anyone
a blank form. What a drafter needs is already in the warehouse: the schema, how
heavily the table is used, and the queries people actually write against it.
The filters and joins analysts repeat every day are the most accurate
description of a table that exists, and nobody wrote them down for that purpose.

TWO BOUNDARIES, BOTH DELIBERATE.

Nothing here writes to the catalog. It writes a review file. A draft is a
proposal for a human to accept, and a catalog that quietly fills itself with
plausible guesses is worse than an empty one: an empty catalog is distrusted
correctly, a confidently wrong one is not.

Nothing here sends a literal value anywhere. Real query text is full of them --
WHERE email = 'someone@example.com', WHERE account_id = 55213 -- and query
history is one of the easiest places to leak customer data from, precisely
because it looks like metadata. Every literal is replaced before the text
leaves this module, and the tests pin that.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from google.cloud import bigquery

from .config import Config

# Strings go first and identifiers second, which is not the obvious order.
# A backtick inside a string literal -- WHERE note = 'the `old` system' -- would
# otherwise let the identifier rule park part of a value and carry it through
# the redaction untouched. Killing the strings first means no stray backtick
# survives to confuse it.
_STRINGS = (
    (re.compile(r"\br'[^']*'", re.I), "'?'"),            # raw strings
    (re.compile(r'\br"[^"]*"', re.I), '"?"'),
    (re.compile(r"'(?:[^']|'')*'"), "'?'"),              # 'anything', '' escaped
    (re.compile(r'"(?:[^"]|"")*"'), '"?"'),              # "anything"
)

_NUMBERS = (
    (re.compile(r"\b\d+\.\d+\b"), "?"),                  # decimals before integers
    (re.compile(r"\b\d+\b"), "?"),
)

# Backtick-quoted names are identifiers, not values: `catalog-demo-19514.x.y`
# is where the data lives, not something about it. Redacting its digits turned
# every table reference into `catalog-demo-?.x.y`, which hides nothing and
# makes the evidence harder to read.
_IDENTIFIER = re.compile(r"`[^`]*`")


def redact_sql(sql: str) -> str:
    """Replace every literal in a query with a placeholder.

    Keeps the shape of the query, which is the useful part: which columns are
    filtered, which are grouped, what joins what. Loses every value, which is
    the part that must not travel.
    """
    out = sql
    for pattern, replacement in _STRINGS:
        out = pattern.sub(replacement, out)

    kept: list[str] = []

    def _token(i: int) -> str:
        # Letters, not digits: a placeholder containing a number is itself
        # redacted by the numeric rules below, and then the identifier cannot
        # be put back.
        return "\x00" + "".join(chr(97 + int(d)) for d in str(i)) + "\x00"

    def _park(match: re.Match) -> str:
        kept.append(match.group(0))
        return _token(len(kept) - 1)

    out = _IDENTIFIER.sub(_park, out)
    for pattern, replacement in _NUMBERS:
        out = pattern.sub(replacement, out)
    for i, name in enumerate(kept):
        out = out.replace(_token(i), name)
    return re.sub(r"\s+", " ", out).strip()


def _people(n: int) -> str:
    return "1 person" if n == 1 else f"{n} people"


@dataclass(frozen=True)
class Evidence:
    """Everything a drafter is allowed to see about one table."""
    full_name: str
    table_type: str | None
    columns: list[dict]
    queries_30d: int
    distinct_callers_30d: int
    sample_queries: list[str]
    missing: list[str]


_QUERY_SQL = """
SELECT ANY_VALUE(j.query) AS query, COUNT(*) AS runs
FROM `{project}`.`region-{region}`.INFORMATION_SCHEMA.JOBS AS j,
  UNNEST(j.referenced_tables) AS t
WHERE j.creation_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 30 DAY)
  AND j.job_type = 'QUERY' AND j.state = 'DONE' AND j.error_result IS NULL
  AND j.statement_type = 'SELECT'
  AND t.project_id = '{project}' AND t.dataset_id = '{dataset}' AND t.table_id = '{table}'
GROUP BY j.query_info.query_hashes.normalized_literals
ORDER BY runs DESC
LIMIT {limit}
"""


def sample_queries(cfg: Config, dataset: str, table: str, limit: int = 5,
                   bq: bigquery.Client | None = None) -> list[str]:
    """The most-repeated query shapes against one table, with every literal gone.

    Grouped by BigQuery's own normalized-literals hash, so five runs of the same
    report with different dates count once and the list shows five DIFFERENT
    things people do rather than the same thing five times.
    """
    bq = bq or bigquery.Client(project=cfg.project)
    sql = _QUERY_SQL.format(project=cfg.project, region=cfg.region.lower(),
                            dataset=dataset, table=table, limit=limit)
    return [redact_sql(r["query"]) for r in bq.query(sql).result() if r["query"]]


def evidence_for(row: dict, queries: list[str]) -> Evidence:
    return Evidence(
        full_name=row["full_name"],
        table_type=row.get("table_type"),
        columns=row.get("columns") or [],
        queries_30d=int(row.get("queries_30d") or 0),
        distinct_callers_30d=int(row.get("distinct_callers_30d") or 0),
        sample_queries=queries,
        missing=list(row.get("gaps") or ()),
    )


def prompt(ev: Evidence) -> str:
    """The drafting request. Deliberately asks for uncertainty to be stated.

    A drafter that must say "unclear" when the evidence is thin produces a
    review queue a human can trust: the confident entries can be skimmed and
    the hedged ones get read properly. One that always answers produces a queue
    where every line must be checked, which is the same as no queue.
    """
    cols = "\n".join(
        f"  {c['name']} {c.get('type', '')}"
        + (f" -- {c['description']}" if c.get("description") else "")
        for c in ev.columns
    )
    queries = "\n\n".join(ev.sample_queries) or "  (no queries recorded in the last 30 days)"
    return (
        "Draft the business context for one BigQuery table. You are writing a "
        "proposal for its owning team to correct, not a final answer.\n\n"
        f"Table: {ev.full_name} ({ev.table_type or 'unknown type'})\n"
        f"Queried {ev.queries_30d} times by {_people(ev.distinct_callers_30d)} in the last 30 days.\n"
        f"Missing: {', '.join(ev.missing) or 'nothing'}\n\n"
        f"Columns:\n{cols}\n\n"
        "Queries people run against it, with all literal values removed:\n"
        f"{queries}\n\n"
        "Propose: grain (what one row is), domain, a one-line description, the "
        "preferred date column if there is more than one date, and how it joins "
        "to other tables.\n\n"
        "Say 'unclear' for anything the evidence above does not support. Do not "
        "infer a grain from the table's name alone, and do not propose an owner: "
        "a query count says who uses a table, not who is answerable for it."
    )


def review_file(ev: Evidence) -> str:
    """What a human opens: the proposal request and the evidence behind it."""
    return (
        f"# {ev.full_name}\n\n"
        f"Missing: {', '.join(ev.missing) or 'nothing'}\n"
        f"Used: {ev.queries_30d} queries by {_people(ev.distinct_callers_30d)} in 30 days\n\n"
        "## Drafting prompt\n\n```\n" + prompt(ev) + "\n```\n\n"
        "## Accept\n\n"
        "Edit the proposal, then put it in the table's aspect with\n"
        "`gcloud dataplex entries update-aspects`. Nothing here reaches the\n"
        "catalog until you do.\n"
    )


def main(argv: list[str] | None = None) -> int:
    """Write a review file for the busiest undocumented tables.

        python -m catalog.draft --config config/catalog.json [--limit 5]
    """
    import argparse
    from pathlib import Path

    from .config import load

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--config", default="config/catalog.json")
    ap.add_argument("--limit", type=int, default=5, help="How many tables to draft.")
    ap.add_argument("--out", default="drafts", help="Directory for the review files.")
    args = ap.parse_args(argv)

    cfg = load(args.config)
    bq = bigquery.Client(project=cfg.project)
    rows = [dict(r) for r in bq.query(
        f"SELECT * FROM `{cfg.project}.{cfg.catalog_dataset}.catalog` "
        f"WHERE ARRAY_LENGTH(gaps) > 0 "
        f"ORDER BY queries_30d DESC, full_name LIMIT {args.limit}",
        location=cfg.region,
    ).result()]
    if not rows:
        print("no tables with gaps; nothing to draft")
        return 0

    out_dir = Path(args.out)
    out_dir.mkdir(exist_ok=True)
    for row in rows:
        queries = sample_queries(cfg, row["dataset_id"], row["table_name"], bq=bq)
        ev = evidence_for(row, queries)
        path = out_dir / f"{row['dataset_id']}.{row['table_name']}.md"
        path.write_text(review_file(ev), encoding="utf-8")
        print(f"{path}  ({ev.queries_30d} queries, {len(queries)} query shapes)")
    print(f"\n{len(rows)} review files. Nothing was written to the catalog.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
