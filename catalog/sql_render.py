"""Fills the ${...} placeholders in the SQL files from the config.

Names are checked by Config before they get here, and the dataset list is written as a
quoted array literal, so nothing from the config can change the shape of a statement.
"""
from __future__ import annotations

import re
from pathlib import Path

from .config import Config

SQL_DIR = Path(__file__).resolve().parent.parent / "sql"
_PLACEHOLDER = re.compile(r"\$\{(\w+)\}")


def values(cfg: Config) -> dict[str, str]:
    return {
        "project": cfg.project,
        "region": cfg.region,
        "catalog": cfg.catalog_dataset,
        "final_datasets": "[" + ", ".join(f"'{d}'" for d in cfg.final_datasets) + "]",
    }


def render(text: str, cfg: Config) -> str:
    vals = values(cfg)

    def sub(match: re.Match) -> str:
        key = match.group(1)
        if key not in vals:
            raise KeyError(f"Unknown placeholder ${{{key}}}")
        return vals[key]

    return _PLACEHOLDER.sub(sub, text)


def statements(text: str) -> list[str]:
    """Splits a rendered file into statements (the files keep ';' out of strings and comments)."""
    body = "\n".join(line for line in text.splitlines() if not line.strip().startswith("--"))
    return [s.strip() for s in body.split(";") if s.strip()]


def sql_files() -> list[Path]:
    return sorted(SQL_DIR.glob("0*.sql"))
