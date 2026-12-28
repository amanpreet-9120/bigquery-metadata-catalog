"""Checks a query against the catalog before anyone runs it.

Every failure in eval/ is an agent writing plausible SQL against the wrong
table: the superseded one whose name matched, the view that is already
aggregated, the date column that is not the one people mean. The catalog
already knows enough to catch all of those. Until now that knowledge only
helped if the model happened to read it carefully and draw the right
conclusion, which is exactly the thing a model does unreliably.

This turns advisory metadata into a check. Nothing is executed and no data is
touched: the query is parsed, the names in it are looked up in the catalog,
and what comes back is a list of findings.

Two levels, and the difference matters. An ERROR is something the catalog can
show will fail or is not allowed. A WARNING is something that will run fine
and probably answer the wrong question, which is the more dangerous of the
two because nothing about the result says so.
"""
from __future__ import annotations

from typing import Iterable, Mapping

import sqlglot
from sqlglot import exp

from . import filtering

ERROR = "error"
WARNING = "warning"
# A note is about the table, not about this query. not_for is true of every
# query that touches the table, so reporting it as a warning cries wolf: the
# reader learns to skim past warnings, and then misses a real one.
NOTE = "note"


def _finding(level: str, message: str) -> dict:
    return {"level": level, "message": message}


def _tables_in(tree: exp.Expression) -> list[str]:
    """Every table named in the query, as written."""
    out = []
    for node in tree.find_all(exp.Table):
        parts = [p for p in (node.catalog, node.db, node.name) if p]
        if parts:
            out.append(".".join(parts))
    return out


def _columns_in(tree: exp.Expression) -> set[str]:
    return {c.name for c in tree.find_all(exp.Column) if c.name and c.name != "*"}


def _date_columns(row: Mapping) -> set[str]:
    return {
        c["name"] for c in (row.get("columns") or ())
        if (c.get("data_type") or "").upper() in ("DATE", "DATETIME", "TIMESTAMP")
    }


def _filtered_columns(tree: exp.Expression) -> set[str]:
    """Columns the query filters or groups on, where a wrong choice is silent."""
    out: set[str] = set()
    for clause in (exp.Where, exp.Group, exp.Having):
        for node in tree.find_all(clause):
            out |= {c.name for c in node.find_all(exp.Column) if c.name}
    return out


def check(sql: str, rows: Iterable[Mapping], principals: set[str]) -> list[dict]:
    """Findings for one query, worst first. Never runs anything."""
    try:
        tree = sqlglot.parse_one(sql, dialect="bigquery")
    except Exception as exc:  # sqlglot raises several types
        return [_finding(ERROR, f"could not parse the query: {exc}")]

    readable = list(filtering.visible_rows(rows, principals))
    by_suffix = {r["full_name"]: r for r in readable}

    def lookup(name: str) -> Mapping | None:
        if name in by_suffix:
            return by_suffix[name]
        matched = [r for r in readable if r["full_name"].endswith("." + name)]
        return matched[0] if len(matched) == 1 else None

    findings: list[dict] = []
    named = _tables_in(tree)
    used = [(n, lookup(n)) for n in named]
    columns = _columns_in(tree)
    filtered = _filtered_columns(tree)

    for name, row in used:
        if row is None:
            # Same message whether the table is hidden or absent, so the check
            # cannot be used to find out which.
            findings.append(_finding(
                ERROR, f"{name}: no table of that name that you can read"))
            continue

        if row.get("superseded_by"):
            findings.append(_finding(
                WARNING,
                f"{name} is superseded by {row['superseded_by']}. "
                f"It is not maintained, so the query will run and the answer will be stale."))

        hidden = {
            c["name"] for c in (row.get("columns") or ())
            if c.get("policy_tags")
        } - {c["name"] for c in filtering.readable_columns(row, principals)}
        for column in sorted(columns & hidden):
            findings.append(_finding(
                ERROR,
                f"{name}.{column} is behind a policy tag you do not hold. "
                f"BigQuery will refuse this query."))

        known = {c["name"] for c in (row.get("columns") or ())}
        preferred = row.get("preferred_date_column")
        if preferred and preferred in known:
            others = (filtered & _date_columns(row)) - {preferred}
            if others and preferred not in filtered:
                findings.append(_finding(
                    WARNING,
                    f"{name}: filtering on {', '.join(sorted(others))} but the preferred "
                    f"date column is {preferred}. Both run; they answer different questions."))

        if row.get("not_for"):
            findings.append(_finding(
                NOTE, f"{name} cannot answer: {row['not_for']}"))

    # A column named nowhere in any table the query reads is either a typo or a
    # table the query forgot to join. Only checked when every table resolved,
    # since an unresolved one would make every column look unknown.
    if used and all(row is not None for _, row in used):
        available = {
            c["name"]
            for _, row in used
            for c in filtering.readable_columns(row, principals)
        }
        # A column already reported as policy-tagged is not also unknown. Two
        # findings for one mistake reads as two mistakes.
        reported = {
            c["name"]
            for _, row in used
            for c in (row.get("columns") or ())
            if c.get("policy_tags")
        }
        for column in sorted(columns - available - reported):
            findings.append(_finding(
                WARNING,
                f"{column} is not a column of any table this query reads"))

    order = {ERROR: 0, WARNING: 1, NOTE: 2}
    findings.sort(key=lambda f: order[f["level"]])
    return findings
