"""Turns BigQuery's access settings into flat rows: who can read which dataset, table or tagged column.

Kept free of Google clients so the rules can be tested on their own. collect_access.py feeds it.

Why not INFORMATION_SCHEMA.OBJECT_PRIVILEGES alone: it needs one dataset, table or view per
query and lists only grants made directly on that object, not ones inherited from the project.
The collector reads dataset access lists, table IAM policies and policy tag IAM policies
instead, and project-level roles are left to the IAM report, as noted in docs/comparison.md.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable, Mapping, Sequence

# Roles that let a principal read table data. Others (metadata only, job runner) are left out.
READ_ROLES = frozenset({
    "roles/bigquery.dataViewer",
    "roles/bigquery.dataEditor",
    "roles/bigquery.dataOwner",
    "roles/bigquery.admin",
    "roles/owner",
    "roles/editor",
    "roles/viewer",
    "READER",
    "WRITER",
    "OWNER",
})
FINE_GRAINED_READER = "roles/datacatalog.categoryFineGrainedReader"

# Dataset access entry types and how they map to an IAM-style principal prefix.
_ENTITY_PREFIX = {
    "userByEmail": "user:",
    "groupByEmail": "group:",
    "domain": "domain:",
    "iamMember": "",
    "specialGroup": "specialGroup:",
}


@dataclass(frozen=True)
class AccessRow:
    dataset_id: str
    table_name: str | None
    column_name: str | None
    level: str  # dataset | table | policy_tag
    principal: str
    role: str
    policy_tag: str | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def dataset_rows(dataset_id: str, entries: Iterable[Mapping]) -> list[AccessRow]:
    """Rows from a dataset's access list. Authorized views and routines are not people, so they are skipped."""
    rows = []
    for entry in entries:
        role = entry.get("role")
        if not role or role not in READ_ROLES:
            continue
        entity_type = entry.get("entity_type")
        prefix = _ENTITY_PREFIX.get(entity_type)
        if prefix is None:
            continue
        rows.append(AccessRow(dataset_id, None, None, "dataset", f"{prefix}{entry['entity_id']}", role))
    return rows


def table_rows(dataset_id: str, table_name: str, bindings: Iterable[Mapping]) -> list[AccessRow]:
    """Rows from a table or view IAM policy, for read roles only."""
    rows = []
    for binding in bindings:
        if binding.get("role") not in READ_ROLES:
            continue
        for member in binding.get("members", ()):
            rows.append(AccessRow(dataset_id, table_name, None, "table", member, binding["role"]))
    return rows


def policy_tag_rows(
    columns: Iterable[Mapping],
    tag_names: Mapping[str, str],
    tag_bindings: Mapping[str, Sequence[Mapping]],
) -> list[AccessRow]:
    """Rows for tagged columns: who holds Fine-Grained Reader on the tag on each column.

    columns: dicts with dataset_id, table_name, field_path, policy_tags (resource names).
    tag_names: policy tag resource name -> display name.
    tag_bindings: policy tag resource name -> IAM bindings on that tag.
    A tagged column with no reader still gets a row with principal 'nobody', so it shows as locked.
    """
    rows = []
    for col in columns:
        for tag in col.get("policy_tags") or ():
            readers = [
                m
                for b in tag_bindings.get(tag, ())
                if b.get("role") == FINE_GRAINED_READER
                for m in b.get("members", ())
            ]
            for member in readers or ["nobody"]:
                rows.append(AccessRow(
                    col["dataset_id"], col["table_name"], col["field_path"], "policy_tag",
                    member, FINE_GRAINED_READER, tag_names.get(tag, tag),
                ))
    return rows


def principals_with_table_access(rows: Iterable[AccessRow], dataset_id: str, table_name: str) -> set[str]:
    """Everyone who can read a table through the dataset or the table itself."""
    return {
        r.principal
        for r in rows
        if r.dataset_id == dataset_id
        and r.level in ("dataset", "table")
        and (r.table_name is None or r.table_name == table_name)
    }
