"""Business context for a table: the fields a data team fills in once and an AI agent reads every time.

The fields live in a Knowledge Catalog custom aspect (knowledge_catalog/business_context_aspect.json).
This module turns an aspect's data into a row and checks it, without any Google client.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

FIELDS = ("owner", "domain", "grain", "refresh_cadence", "certified", "llm_notes")
_CADENCES = {"hourly", "daily", "weekly", "monthly", "ad_hoc"}


@dataclass(frozen=True)
class BusinessContext:
    dataset_id: str
    table_name: str
    owner: str | None = None
    domain: str | None = None
    grain: str | None = None
    refresh_cadence: str | None = None
    certified: bool | None = None
    llm_notes: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def from_aspect(dataset_id: str, table_name: str, data: dict | None) -> BusinessContext:
    data = data or {}
    return BusinessContext(dataset_id, table_name, **{k: data.get(k) for k in FIELDS})


def problems(ctx: BusinessContext) -> list[str]:
    """What is wrong or missing in one table's business context."""
    out = []
    if not ctx.owner:
        out.append("no owner")
    if not ctx.grain:
        out.append("grain not stated")
    if ctx.refresh_cadence and ctx.refresh_cadence not in _CADENCES:
        out.append(f"unknown refresh cadence {ctx.refresh_cadence!r}")
    if ctx.certified and not ctx.owner:
        out.append("certified without an owner")
    return out


def bigquery_entry_name(project: str, location: str, dataset_id: str, table_name: str) -> str:
    """Knowledge Catalog entry name of a BigQuery table (entries are created for BigQuery automatically)."""
    return (
        f"projects/{project}/locations/{location}/entryGroups/@bigquery/entries/"
        f"bigquery.googleapis.com/projects/{project}/datasets/{dataset_id}/tables/{table_name}"
    )


def aspect_key(project: str, aspect_location: str, aspect_type: str) -> str:
    """Key an aspect is stored under in an entry's aspects map."""
    return f"{project}.{aspect_location}.{aspect_type}"
