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
    """Splits a rendered file into statements, respecting string literals.

    This used to split on every ';' and carried a comment promising the files
    kept semicolons out of strings. That promise held until someone wrote a gap
    message reading 'superseded by %s; drop it', which cut a CREATE TABLE in
    half and produced a tokenizer error pointing at a line that was fine. A
    convention a future edit can break silently is not a safeguard, so the
    splitter now understands quotes instead of being promised about them.
    """
    body = "\n".join(line for line in text.splitlines() if not line.strip().startswith("--"))
    out: list[str] = []
    current: list[str] = []
    quote: str | None = None
    i = 0
    while i < len(body):
        ch = body[i]
        if quote:
            current.append(ch)
            if ch == quote:
                # '' and "" escape the quote character inside a literal.
                if i + 1 < len(body) and body[i + 1] == quote:
                    current.append(body[i + 1])
                    i += 1
                else:
                    quote = None
        elif ch in "'\"`":
            quote = ch
            current.append(ch)
        elif ch == ";":
            out.append("".join(current))
            current = []
        else:
            current.append(ch)
        i += 1
    out.append("".join(current))
    return [s.strip() for s in out if s.strip()]


def sql_files() -> list[Path]:
    return sorted(SQL_DIR.glob("0*.sql"))
