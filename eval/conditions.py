"""What an agent is shown about each table, at three levels of catalog.

The question this directory answers is whether the catalog is worth
maintaining. The only way to answer it is to hold the agent and the questions
still and change what metadata it can see.

Three conditions, each a superset of the one before:

  names         table and column names. What an agent gets from a warehouse
                with no catalog at all.
  descriptions  plus the table and column descriptions. What most teams have
                after someone spends a week writing them.
  catalog       plus owner, grain, certification, domain, refresh cadence and
                the business-context aspect. What Knowledge Catalog holds.
  golden        plus verified queries: questions a team has already answered
                against this table, with the SQL that answered them. Google
                calls these verified queries and positions them as guardrails
                against hallucinated joins and wrong tables.

A warning about the fourth level, because it is the easy one to fake. If the
verified queries are the test questions, the selector matches a question to a
copy of itself and the level scores 100% while measuring nothing. The ones
here were written from each table's stated purpose and its own columns, before
looking at which questions the other levels get wrong, and they were not
revised afterwards to improve the number. Vocabulary overlap with the test set
is the mechanism by which they could help, so the overlap has to arise from
both sets describing the same tables, not from one being copied from the other.

The text produced here is the entire difference between the three runs. The
selector, the questions and the scoring are identical, so any change in the
result comes from the metadata and nothing else.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

LEVELS = ("names", "descriptions", "catalog", "golden")


@dataclass
class Table:
    full_name: str
    dataset_id: str
    table_name: str
    columns: list[dict]
    description: str | None = None
    owner: str | None = None
    grain: str | None = None
    domain: str | None = None
    refresh_cadence: str | None = None
    certified: bool | None = None
    table_type: str | None = None
    superseded_by: str | None = None
    preferred_date_column: str | None = None
    join_hints: str | None = None
    not_for: str | None = None
    golden_queries: list[dict] | None = None

    @property
    def short_name(self) -> str:
        return f"{self.dataset_id}.{self.table_name}"

    def text(self, level: str) -> str:
        """What the agent sees about this table at this level."""
        if level not in LEVELS:
            raise ValueError(f"unknown level: {level}")

        lines = [self.short_name]
        lines += [c["name"] for c in self.columns]

        if level == "names":
            return "\n".join(lines)

        if self.description:
            lines.append(self.description)
        for c in self.columns:
            if c.get("description"):
                lines.append(f"{c['name']}: {c['description']}")

        if level == "descriptions":
            return "\n".join(lines)

        # The catalog level. Written as plain sentences rather than a field
        # dump, because that is how it reaches a model: in a prompt, where a
        # label on its own carries less than a sentence that uses it.
        if self.grain:
            lines.append(f"Each row is {self.grain}.")
        if self.certified is True:
            lines.append("This is a certified, published table.")
        elif self.certified is False:
            lines.append("Not certified. Check before using it for a reported number.")
        if self.owner:
            lines.append(f"Owned by {self.owner}.")
        if self.domain:
            lines.append(f"Domain: {self.domain}.")
        if self.refresh_cadence:
            lines.append(f"Refreshed {self.refresh_cadence}.")
        if self.table_type and self.table_type.upper() == "VIEW":
            lines.append("This is a view, already aggregated.")
        # The four fields a machine cannot infer. Note that three of them are
        # negative or redirecting information: they tell a reader what NOT to
        # do. A word matcher cannot represent negation at all, so these lines
        # can only ever raise a table's score, including on the questions they
        # exist to rule it out of. That is the point of measuring them.
        if self.superseded_by:
            lines.append(f"Superseded by {self.superseded_by}. Do not use it.")
        if self.not_for:
            lines.append(f"Cannot answer: {self.not_for}")
        if self.preferred_date_column:
            lines.append(f"Filter on {self.preferred_date_column} unless asked otherwise.")
        if self.join_hints:
            lines.append(self.join_hints)

        if level == "catalog":
            return "\n".join(lines)

        # The golden level. The question text carries the vocabulary a person
        # actually uses; the SQL carries the columns and the filters that
        # answered it. Both are included, because an agent reading this is
        # choosing a table and then writing a query against it.
        for q in self.golden_queries or ():
            lines.append(f"Answered before: {q['question']}")
            lines.append(q["sql"])
        return "\n".join(lines)

    def gaps(self) -> list[str]:
        # Mirrors the rule in sql/04_catalog.sql: a superseded table reports
        # one gap, not four. Describing the columns of a table you have already
        # replaced is work that should not be done, and a queue carrying work
        # that should not be done is one people stop working.
        if self.superseded_by:
            return [f"superseded by {self.superseded_by}; drop it"]
        out = []
        if not self.description:
            out.append("no table description")
        if not self.owner:
            out.append("no owner")
        if not self.grain:
            out.append("no grain")
        missing = [c["name"] for c in self.columns if not c.get("description")]
        if missing:
            out.append(f"columns with no description: {', '.join(missing)}")
        return out


def load_tables(path: str | Path) -> list[Table]:
    """Read the catalog export that `catalog.build` produces."""
    records = json.loads(Path(path).read_text(encoding="utf-8"))
    return [
        Table(
            full_name=r["full_name"],
            dataset_id=r["dataset_id"],
            table_name=r["table_name"],
            columns=r.get("columns") or [],
            description=r.get("description"),
            owner=r.get("owner"),
            grain=r.get("grain"),
            domain=r.get("domain"),
            refresh_cadence=r.get("refresh_cadence"),
            certified=r.get("certified"),
            table_type=r.get("table_type"),
            superseded_by=r.get("superseded_by"),
            preferred_date_column=r.get("preferred_date_column"),
            join_hints=r.get("join_hints"),
            not_for=r.get("not_for"),
            golden_queries=r.get("golden_queries") or [],
        )
        for r in records
    ]


def describe_gaps(tables: Iterable[Table]) -> str:
    lines = []
    for t in tables:
        gaps = t.gaps()
        if gaps:
            lines.append(f"{t.short_name}: {'; '.join(gaps)}")
    return "\n".join(lines) if lines else "no gaps"
