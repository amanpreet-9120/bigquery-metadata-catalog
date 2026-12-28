"""Business context for a table: the fields a data team fills in once and an AI agent reads every time.

The fields live in a Knowledge Catalog custom aspect (knowledge_catalog/business_context_aspect.json).
This module turns an aspect's data into a row and checks it, without any Google client.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

FIELDS = ("owner", "domain", "grain", "refresh_cadence", "certified", "llm_notes",
          "superseded_by", "preferred_date_column", "join_hints", "not_for")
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
    superseded_by: str | None = None
    preferred_date_column: str | None = None
    join_hints: str | None = None
    not_for: str | None = None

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
    if ctx.certified and ctx.superseded_by:
        out.append("certified but superseded")
    return out


def bigquery_entry_name(project: str, location: str, dataset_id: str, table_name: str) -> str:
    """Knowledge Catalog entry name of a BigQuery table (entries are created for BigQuery automatically)."""
    return (
        f"projects/{project}/locations/{location}/entryGroups/@bigquery/entries/"
        f"bigquery.googleapis.com/projects/{project}/datasets/{dataset_id}/tables/{table_name}"
    )


def aspect_key_suffix(aspect_location: str, aspect_type: str) -> str:
    """The part of an aspect's map key that does not depend on how the project is named."""
    return f".{aspect_location}.{aspect_type}"


def find_aspect(aspects, aspect_location: str, aspect_type: str):
    """The business-context aspect in an entry's aspects map, or None.

    Dataplex keys the map by project NUMBER, not project ID: the aspect
    attached as `<project-id>.global.business-context` comes back under
    `3333694659.global.business-context`. Building the key from cfg.project,
    which holds the id, therefore never matched, and every table was recorded
    as having no business context at all. Nothing errored. The owner, grain
    and certified columns were simply empty on every run, which is the whole
    point of the catalog.

    Matching on the suffix is right rather than merely convenient: the
    location and the aspect type identify the aspect, and whether the project
    appears as a number or an id is Dataplex's business, not ours.
    """
    suffix = aspect_key_suffix(aspect_location, aspect_type)
    for key, aspect in aspects.items():
        if key.endswith(suffix):
            return aspect
    return None
