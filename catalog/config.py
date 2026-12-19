"""Settings for one catalog. Kept in a small JSON file so a new project is a new file, not new code."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

_NAME = re.compile(r"^[A-Za-z0-9_\-]+$")


@dataclass(frozen=True)
class Config:
    project: str
    region: str
    catalog_dataset: str
    final_datasets: tuple[str, ...]
    business_aspect_type: str = "business-context"
    aspect_location: str = "global"
    required_labels: tuple[str, ...] = ("owner",)
    llm_callers: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def __post_init__(self):
        for value in (self.project, self.region, self.catalog_dataset, *self.final_datasets):
            if not _NAME.match(value):
                raise ValueError(f"Not a valid BigQuery name: {value!r}")
        if not self.final_datasets:
            raise ValueError("List at least one final dataset")

    @property
    def location(self) -> str:
        """Location string used by Knowledge Catalog (multi-regions stay lowercase, as in 'eu' or 'us')."""
        return self.region.lower()


def load(path: str | Path) -> Config:
    raw = json.loads(Path(path).read_text())
    callers = {k: tuple(v) for k, v in raw.get("llm_callers", {}).items()}
    return Config(
        project=raw["project"],
        region=raw["region"],
        catalog_dataset=raw.get("catalog_dataset", "meta"),
        final_datasets=tuple(raw["final_datasets"]),
        business_aspect_type=raw.get("business_aspect_type", "business-context"),
        aspect_location=raw.get("aspect_location", "global"),
        required_labels=tuple(raw.get("required_labels", ["owner"])),
        llm_callers=callers,
    )
