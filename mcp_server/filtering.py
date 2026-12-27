"""What an AI agent may see of the catalog, decided before anything reaches the model.

A catalog row lists who can read the table (its 'access' grants). An agent acts for a caller;
the caller's principals (their user and groups) decide which rows the agent may search and
which tagged columns it may be told about. Column names behind a policy tag the caller can't
read are kept out, so the model can't write SQL against them or guess what they hold.
"""
from __future__ import annotations

import re
from typing import Iterable, Mapping, Sequence

PUBLIC_PRINCIPALS = frozenset({"allUsers", "allAuthenticatedUsers", "specialGroup:allAuthenticatedUsers"})


def can_read_table(row: Mapping, principals: set[str]) -> bool:
    for grant in row.get("access") or ():
        if grant["level"] not in ("dataset", "table"):
            continue
        if grant["principal"] in principals or grant["principal"] in PUBLIC_PRINCIPALS:
            return True
    return False


def readable_columns(row: Mapping, principals: set[str]) -> list[Mapping]:
    """Columns the caller may see. A column with a policy tag needs Fine-Grained Reader on it."""
    allowed_tagged = {
        g["column_name"]
        for g in row.get("access") or ()
        if g["level"] == "policy_tag" and g["principal"] in principals
    }
    out = []
    for col in row.get("columns") or ():
        if col.get("policy_tags") and col["name"] not in allowed_tagged:
            continue
        out.append(col)
    return out


def visible_rows(rows: Iterable[Mapping], principals: set[str]) -> list[Mapping]:
    return [r for r in rows if can_read_table(r, principals)]


def _terms(text: str) -> list[str]:
    return [t for t in re.split(r"\W+", text.lower()) if t]


def score(row: Mapping, terms: Sequence[str]) -> int:
    """Plain word overlap: table name counts most, then description, then column names and descriptions.
    Good enough for a few hundred tables; swap in vector search when the catalog gets larger."""
    if not terms:
        return 0
    name = row["table_name"].lower()
    desc = (row.get("description") or "").lower()
    cols = " ".join(
        f"{c['name']} {c.get('description') or ''}" for c in row.get("columns") or ()
    ).lower()
    total = 0
    for t in terms:
        total += 5 * (t in name) + 3 * (t in desc) + 1 * (t in cols)
        total += 2 * (t in (row.get("domain") or "").lower())
    return total


def search(rows: Iterable[Mapping], query: str, principals: set[str], limit: int = 10) -> list[dict]:
    terms = _terms(query)
    hits = []
    for row in visible_rows(rows, principals):
        s = score(row, terms)
        if s > 0:
            hits.append((s, bool(row.get("certified")), row))
    hits.sort(key=lambda h: (-h[0], not h[1], h[2]["full_name"]))
    return [summary(r) for _, _, r in hits[:limit]]


def summary(row: Mapping) -> dict:
    return {
        "table": row["full_name"],
        "description": row.get("description"),
        "domain": row.get("domain"),
        "certified": bool(row.get("certified")),
        "gaps": list(row.get("gaps") or ()),
    }


def readable_golden_queries(row: Mapping, principals: set[str]) -> list[Mapping]:
    """Verified queries the caller may be shown.

    A verified query is a question plus the SQL that answered it, so its SQL
    names columns. Where one of those columns sits behind a policy tag the
    caller does not hold, showing the query hands over the very column name
    that readable_columns() withholds, along with how to use it. The query is
    dropped whole rather than redacted: a verified query with a column removed
    is no longer verified, and editing someone's checked SQL to make it safe
    is a good way to publish SQL that is neither.
    """
    readable = {c["name"] for c in readable_columns(row, principals)}
    hidden = {c["name"] for c in row.get("columns") or ()} - readable
    if not hidden:
        return list(row.get("golden_queries") or ())
    out = []
    for query in row.get("golden_queries") or ():
        text = f"{query.get('question', '')} {query.get('sql', '')}"
        if any(re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text) for name in hidden):
            continue
        out.append(query)
    return out


def describe(row: Mapping, principals: set[str]) -> dict:
    cols = readable_columns(row, principals)
    hidden = len(row.get("columns") or ()) - len(cols)
    return {
        "table": row["full_name"],
        "type": row.get("table_type"),
        "description": row.get("description"),
        "owner": row.get("owner"),
        "domain": row.get("domain"),
        "grain": row.get("grain"),
        "refresh_cadence": row.get("refresh_cadence"),
        "certified": bool(row.get("certified")),
        "notes_for_agents": row.get("llm_notes"),
        "columns": [
            {"name": c["name"], "type": c["data_type"], "description": c.get("description")}
            for c in cols
        ],
        "verified_queries": [
            {"question": q.get("question"), "sql": q.get("sql")}
            for q in readable_golden_queries(row, principals)
        ],
        "columns_hidden_by_policy": hidden,
        "gaps": list(row.get("gaps") or ()),
    }


def principals_for(caller: str, mapping: Mapping[str, Sequence[str]]) -> set[str]:
    """The caller's own principal plus any groups configured for it."""
    own = caller if ":" in caller else f"user:{caller}"
    if caller.endswith(".gserviceaccount.com") and ":" not in caller:
        own = f"serviceAccount:{caller}"
    return {own, *mapping.get(caller, ())}
