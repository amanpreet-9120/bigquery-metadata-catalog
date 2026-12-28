"""MCP server that lets an AI agent search the catalog and read one table's description,
limited to what the caller is allowed to read.

    CATALOG_CONFIG=config/catalog.json CATALOG_CALLER=analytics-agent@... python -m mcp_server.server

The caller is fixed when the server starts (one server per agent identity). The catalog is
read from BigQuery once and cached for CATALOG_TTL_SECONDS (default 600), so the agent's
lookups cost nothing extra. For local trying out, CATALOG_FILE points at a JSON export instead.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from catalog.config import load
from mcp_server import filtering, sql_check

_cache: dict = {"rows": None, "at": 0.0}


def _load_rows() -> list[dict]:
    ttl = float(os.environ.get("CATALOG_TTL_SECONDS", "600"))
    if _cache["rows"] is not None and time.time() - _cache["at"] < ttl:
        return _cache["rows"]
    path = os.environ.get("CATALOG_FILE")
    if path:
        rows = json.loads(Path(path).read_text())
    else:
        from google.cloud import bigquery

        cfg = load(os.environ["CATALOG_CONFIG"])
        client = bigquery.Client(project=cfg.project)
        sql = f"SELECT * EXCEPT (view_definition) FROM `{cfg.project}.{cfg.catalog_dataset}.catalog`"
        rows = [dict(r.items()) for r in client.query(sql, location=cfg.region).result()]
    _cache.update(rows=rows, at=time.time())
    return rows


def _principals() -> set[str]:
    caller = os.environ["CATALOG_CALLER"]
    mapping = {}
    if os.environ.get("CATALOG_CONFIG"):
        mapping = load(os.environ["CATALOG_CONFIG"]).llm_callers
    return filtering.principals_for(caller, mapping)


server = MCPServer(
    name="bigquery-catalog",
    instructions=(
        "Use search_catalog to find tables for a question, then describe_table before writing SQL. "
        "Only use tables and columns these tools return. Prefer certified tables. "
        "If a table lists gaps, say so when you rely on it. "
        "Call check_sql on every query you write before showing it to the user. "
        "Use list_domains when you do not know what the business records, "
        "find_column when you know the field but not the table, "
        "list_gaps for what needs documenting, and explain_access to show why a table is readable."
    ),
)


@server.tool(description="Find final BigQuery tables and views that match a question or topic. "
                         "Returns table names, descriptions and whether each is certified.")
def search_catalog(query: str, limit: int = 10) -> list[dict]:
    return filtering.search(_load_rows(), query, _principals(), max(1, min(limit, 25)))


@server.tool(description="Describe one table: purpose, owner, grain, refresh, columns you may use and "
                         "notes for agents. Takes the full name or just dataset.table.")
def describe_table(table: str) -> dict:
    principals = _principals()
    row, error = filtering.resolve(_load_rows(), table, principals)
    return filtering.describe(row, principals) if row else {"error": error}


@server.tool(description="List tables that are missing documentation, an owner, or column "
                         "descriptions. Optionally filter to one owner. Use this to find what "
                         "needs fixing, not to answer a data question.")
def list_gaps(owner: str | None = None, limit: int = 25) -> list[dict]:
    return filtering.gaps(_load_rows(), _principals(), owner, max(1, min(limit, 100)))


@server.tool(description="Find columns matching a description across every table you can read, "
                         "for when you know the field you need but not the table. Returns the "
                         "table, column, type and description.")
def find_column(query: str, limit: int = 10) -> list[dict]:
    return filtering.find_columns(_load_rows(), query, _principals(), max(1, min(limit, 25)))


@server.tool(description="Explain why you can read a table and what is withheld on it: which "
                         "grant gives you access, which policy tags you hold, and how many "
                         "columns are hidden behind tags you do not. Takes the full name "
                         "or just dataset.table.")
def explain_access(table: str) -> dict:
    principals = _principals()
    row, error = filtering.resolve(_load_rows(), table, principals)
    return filtering.explain(row, principals) if row else {"error": error}


@server.tool(description="Check a query against the catalog BEFORE running it. Reports a "
                         "superseded table, a column you may not read, a date column that is "
                         "not the preferred one, and columns that belong to no table in the "
                         "query. Runs nothing and reads no data. Call this on any SQL you write.")
def check_sql(sql: str) -> dict:
    findings = sql_check.check(sql, _load_rows(), _principals())
    return {
        "findings": findings,
        "ok": not any(f["level"] == sql_check.ERROR for f in findings),
    }


@server.tool(description="List the business domains in the warehouse and how many tables each "
                         "has. Use this first when you do not yet know what this business "
                         "records, instead of guessing table names.")
def list_domains() -> list[dict]:
    return filtering.domains(_load_rows(), _principals())


@server.tool(description="How heavily a table is used and who owns it. Use it to judge whether "
                         "a table is current, or to tell the user who to ask. Returns counts "
                         "only, never who ran what.")
def who_uses(table: str) -> dict:
    return filtering.who_uses(_load_rows(), table, _principals())


@server.tool(description="Gather what is known about an undocumented table so you can PROPOSE "
                         "its business context for a human to approve. Returns the schema, the "
                         "usage and what is missing. Your proposal is a suggestion to be "
                         "checked, never an answer: say 'unclear' where the evidence does not "
                         "support one, and never propose an owner, because usage says who reads "
                         "a table and not who is answerable for it. Nothing you write here "
                         "reaches the catalog.")
def draft_context(table: str) -> dict:
    principals = _principals()
    row, error = filtering.resolve(_load_rows(), table, principals)
    if row is None:
        return {"error": error}
    return {
        "table": row["full_name"],
        "type": row.get("table_type"),
        "missing": list(row.get("gaps") or ()),
        "queries_30d": int(row.get("queries_30d") or 0),
        "distinct_callers_30d": int(row.get("distinct_callers_30d") or 0),
        "columns": filtering.readable_columns(row, principals),
        "propose": ["grain", "domain", "description", "not_for"],
        "note": ("Past query shapes are not available here; run catalog.draft for those. "
                 "Propose only what the columns and usage above support."),
    }



if __name__ == "__main__":
    server.run("stdio")
