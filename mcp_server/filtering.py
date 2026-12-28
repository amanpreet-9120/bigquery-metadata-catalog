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
    # Underscore is a word character to \W, so splitting on \W alone leaves
    # booking_id as one token and "booking" never matches it. Every column
    # name in a warehouse is snake_case, so the underscore has to split too.
    return [t for t in re.split(r"[\W_]+", text.lower()) if t]


def score(row: Mapping, terms: Sequence[str], columns: Sequence[Mapping] | None = None) -> int:
    """Plain word overlap: table name counts most, then description, then column names and descriptions.
    Good enough for a few hundred tables; swap in vector search when the catalog gets larger.

    `columns` is the columns the caller may see, and search() passes the
    filtered list. Scoring on every column instead would let a hidden one
    raise a table's rank, so searching for a policy-tagged column name would
    reveal through the ordering that such a column exists. Quiet, but it is
    the same leak readable_columns() exists to prevent.
    """
    if not terms:
        return 0
    name = row["table_name"].lower()
    desc = (row.get("description") or "").lower()
    visible = row.get("columns") or () if columns is None else columns
    cols = " ".join(
        f"{c['name']} {c.get('description') or ''}" for c in visible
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
        s = score(row, terms, readable_columns(row, principals))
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


def resolve(rows, table: str, principals: set[str]) -> tuple[dict | None, str | None]:
    """Find the one readable row `table` names, however fully the caller spelled it.

    An agent reads `sales_final.bookings` out of a search result, or a person
    types `bookings`, and neither is the project-qualified name the catalog
    stores. Requiring the full name turns a correct question into an error the
    agent then has to recover from, so accept any unambiguous suffix and say so
    plainly when a short name matches more than one table.
    """
    readable = list(visible_rows(rows, principals))
    for row in readable:
        if row["full_name"] == table:
            return row, None

    suffix = "." + table.strip(".")
    matched = [row for row in readable if row["full_name"].endswith(suffix)]
    if len(matched) == 1:
        return matched[0], None
    if matched:
        names = ", ".join(sorted(row["full_name"] for row in matched))
        return None, f"{table!r} matches more than one table: {names}. Use the full name."
    return None, f"No table {table!r} that you can read. Use search_catalog to find one."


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
        "superseded_by": row.get("superseded_by"),
        "preferred_date_column": row.get("preferred_date_column"),
        "join_hints": row.get("join_hints"),
        "not_for": row.get("not_for"),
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


def gaps(
    rows: Iterable[Mapping], principals: set[str], owner: str | None = None, limit: int = 25
) -> list[dict]:
    """Tables the caller can see that are missing something, worst first.

    The steward's view rather than the analyst's: not "which table answers my
    question" but "what should my team fix". Filtered by the caller like
    everything else, so a gap on a table you cannot read is not your business
    and does not tell you the table exists.
    """
    out = []
    for row in visible_rows(rows, principals):
        found = list(row.get("gaps") or ())
        if not found:
            continue
        if owner is not None and owner.lower() not in (row.get("owner") or "").lower():
            continue
        out.append({
            "table": row["full_name"],
            "owner": row.get("owner"),
            "gaps": found,
            "queries_30d": int(row.get("queries_30d") or 0),
            "distinct_callers_30d": int(row.get("distinct_callers_30d") or 0),
        })
    # Busiest first, not worst first. A table with four gaps that nobody queries
    # is not the place to start; one with a single gap that thirty people hit
    # every morning is. Sorting by how broken a table looks optimises the list
    # for appearing thorough rather than for being worked through.
    out.sort(key=lambda g: (-g["queries_30d"], -len(g["gaps"]), g["table"]))
    return out[:limit]


def find_columns(
    rows: Iterable[Mapping], query: str, principals: set[str], limit: int = 10
) -> list[dict]:
    """Columns matching a description, across every table the caller can read.

    People often know the field they want and not the table it is on. Only
    readable columns are searched, so this cannot become a way to discover
    that a policy-tagged column exists.
    """
    terms = _terms(query)
    if not terms:
        return []
    hits = []
    for row in visible_rows(rows, principals):
        for col in readable_columns(row, principals):
            # Whole words, not substrings. Matching on substrings makes "venue"
            # hit the column "revenue", which it did the first time this ran.
            name = set(_terms(col["name"]))
            description = set(_terms(col.get("description") or ""))
            found = sum(3 * (t in name) + 1 * (t in description) for t in terms)
            if found:
                hits.append((found, bool(row.get("certified")), row, col))
    hits.sort(key=lambda h: (-h[0], not h[1], h[2]["full_name"], h[3]["name"]))
    return [
        {
            "table": row["full_name"],
            "column": col["name"],
            "type": col.get("data_type"),
            "description": col.get("description"),
            "certified": bool(row.get("certified")),
        }
        for _, _, row, col in hits[:limit]
    ]


def explain(row: Mapping, principals: set[str]) -> dict:
    """Why the caller can read this table, and what is withheld on it.

    Only ever called for a table the caller can already see. There is no
    "why can I not read X", because answering that would confirm X exists,
    turning this into a way to enumerate the tables being hidden.

    Withheld columns are reported as a count plus the policy tags involved,
    never by name. The tag is what you would ask to be granted, so naming it
    is useful; the column name is the thing being protected.
    """
    mine = [
        g
        for g in row.get("access") or ()
        if g.get("principal") in principals or g.get("principal") in PUBLIC_PRINCIPALS
    ]
    readable = {c["name"] for c in readable_columns(row, principals)}
    withheld = [c for c in row.get("columns") or () if c["name"] not in readable]
    tags = sorted({t for c in withheld for t in (c.get("policy_tags") or ())})
    return {
        "table": row["full_name"],
        "readable_because": [
            {"level": g.get("level"), "principal": g.get("principal"), "role": g.get("role")}
            for g in mine
            if g.get("level") != "policy_tag"
        ],
        "policy_tags_you_hold": sorted(
            {g.get("policy_tag") for g in mine if g.get("level") == "policy_tag" and g.get("policy_tag")}
        ),
        "columns_withheld": len(withheld),
        "withheld_behind_tags": tags,
    }


def principals_for(caller: str, mapping: Mapping[str, Sequence[str]]) -> set[str]:
    """The caller's own principal plus any groups configured for it."""
    own = caller if ":" in caller else f"user:{caller}"
    if caller.endswith(".gserviceaccount.com") and ":" not in caller:
        own = f"serviceAccount:{caller}"
    return {own, *mapping.get(caller, ())}


def domains(rows, principals: set[str]) -> list[dict]:
    """The shape of the warehouse, for an agent that has just arrived.

    Search only helps someone who already knows roughly what to search for. A
    model with no idea what this business even records guesses table names,
    which is the worst way to start.
    """
    counts: dict[str, dict] = {}
    for row in visible_rows(rows, principals):
        name = row.get("domain") or "(no domain set)"
        entry = counts.setdefault(name, {"domain": name, "tables": 0, "certified": 0})
        entry["tables"] += 1
        if row.get("certified"):
            entry["certified"] += 1
    return sorted(counts.values(), key=lambda d: (-d["tables"], d["domain"]))


def who_uses(rows, table: str, principals: set[str]) -> dict:
    """How heavily a table is used. Sometimes the answer to a data question is
    a person to ask rather than a query to write.

    Counts only. The query history records the email of whoever ran each query
    and that is not returned: how many people use a table is useful, which
    named colleagues looked at what last week is surveillance.
    """
    row, error = resolve(rows, table, principals)
    if row is None:
        return {"error": error}
    return {
        "table": row["full_name"],
        "queries_30d": int(row.get("queries_30d") or 0),
        "distinct_callers_30d": int(row.get("distinct_callers_30d") or 0),
        "last_queried_at": row.get("last_queried_at"),
        "owner": row.get("owner"),
    }
