"""Choosing a table for a question, which is the decision that gets measured.

An agent answering a question about the warehouse makes one choice that
decides whether the number is right: which table to read. Everything after
that is SQL. So the thing worth measuring is how often that choice is
correct, and how much the catalog changes it.

Two selectors behind one interface.

  LexicalSelector  offline, deterministic, no key and no network. It scores
                   each table by term overlap against whatever metadata the
                   condition exposes. It is NOT a model and the README does
                   not claim it is. It exists so the numbers in this repo can
                   be reproduced by anyone who clones it, and so the effect
                   of the metadata can be seen without paying for it.

  ClaudeSelector   the real thing, behind a flag. Same prompt per condition,
                   same scoring.

Both see exactly the text that conditions.py produces for the level being
run, and nothing else. In particular neither is given the certified flag as
a rule to follow; certification reaches them only as a sentence in the table's
description, the same way it would reach a model through a prompt. Hard-coding
a preference for certified tables would manufacture the result this directory
is supposed to measure.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from dataclasses import dataclass
from typing import Protocol

from eval.conditions import Table

_WORD = re.compile(r"[a-z0-9]+")
_STOP = {
    "the", "a", "an", "of", "in", "on", "for", "to", "and", "or", "is", "are",
    "was", "were", "we", "our", "us", "how", "many", "much", "what", "which",
    "who", "did", "do", "does", "have", "has", "had", "get", "give", "me",
    "with", "by", "at", "from", "that", "this", "it", "be", "been", "last",
    "next", "first", "most", "total", "average", "per", "all", "any", "their",
}


def terms(text: str) -> list[str]:
    """Words that carry meaning, with a crude singular fold.

    Singulars matter here: a question says "bookings" and a column says
    "booking". Without the fold the lexical selector would fail for a reason
    that has nothing to do with the metadata, which would make the three
    conditions incomparable.
    """
    out = []
    for w in _WORD.findall(text.lower()):
        if w in _STOP or len(w) < 3:
            continue
        if len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        out.append(w)
    return out


@dataclass
class Choice:
    table: str
    score: float
    runner_up: str | None
    margin: float


class Selector(Protocol):
    name: str

    def choose(self, question: str, tables: list[Table], level: str) -> Choice: ...


class LexicalSelector:
    """BM25 over whatever text the condition exposes.

    BM25 rather than something simpler for one specific reason. A richer
    catalog entry is a longer document, so any scorer that does not normalise
    for length will prefer the catalog level for having more words, and any
    scorer that normalises naively, by dividing by length or its square root,
    will swing the other way and prefer whichever table happens to be
    shortest. Both are artefacts of the scorer and both would be reported as
    findings about metadata.

    The first version of this file divided by the square root of the document
    length, and the margin view, being the shortest entry in the warehouse,
    won six questions it had no business winning. BM25's b parameter damps
    length against the average rather than against zero, which is the
    standard answer to exactly this problem.
    """

    name = "lexical"

    def __init__(self, tables: list[Table], level: str, k1: float = 1.5, b: float = 0.75) -> None:
        self.level = level
        self.k1 = k1
        self.b = b
        docs = [terms(t.text(level)) for t in tables]
        self.df = Counter()
        for d in docs:
            self.df.update(set(d))
        self.n = max(1, len(docs))
        self.avg_len = sum(len(d) for d in docs) / self.n if docs else 1.0

    def _idf(self, term: str) -> float:
        df = self.df.get(term, 0)
        return math.log(1 + (self.n - df + 0.5) / (df + 0.5))

    def choose(self, question: str, tables: list[Table], level: str) -> Choice:
        q = terms(question)
        scored: list[tuple[float, str]] = []
        for t in tables:
            doc = Counter(terms(t.text(level)))
            length = sum(doc.values()) or 1
            norm = 1 - self.b + self.b * length / (self.avg_len or 1)
            score = 0.0
            for w in q:
                f = doc.get(w, 0)
                if f:
                    score += self._idf(w) * f * (self.k1 + 1) / (f + self.k1 * norm)
            scored.append((score, t.short_name))
        scored.sort(key=lambda s: (-s[0], s[1]))
        best = scored[0]
        second = scored[1] if len(scored) > 1 else None
        return Choice(
            table=best[1],
            score=round(best[0], 4),
            runner_up=second[1] if second else None,
            margin=round(best[0] - second[0], 4) if second else 0.0,
        )


class ClaudeSelector:
    """Ask a model, with the same metadata the lexical selector sees.

    Not wired up here. It raises rather than silently returning something,
    because a demo that quietly degrades when a key is missing is worse than
    one that stops.
    """

    name = "claude"

    def __init__(self, model: str = "claude-sonnet-4-5") -> None:
        self.model = model
        self.name = f"claude:{model}"
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError(
                "ANTHROPIC_API_KEY is not set. Run with --selector lexical for the "
                "offline numbers, or set a key to measure a real model."
            )

    def prompt(self, question: str, tables: list[Table], level: str) -> str:
        blocks = "\n\n".join(f"<table name=\"{t.short_name}\">\n{t.text(level)}\n</table>" for t in tables)
        return (
            "You answer questions about a data warehouse. Choose the ONE table "
            "best suited to answer the question. Reply with its name and nothing "
            f"else.\n\n{blocks}\n\nQuestion: {question}\nTable:"
        )

    def choose(self, question: str, tables: list[Table], level: str) -> Choice:
        raise NotImplementedError(
            "Wire this to the Anthropic SDK to measure a model. The prompt is "
            "built by self.prompt() and is identical across conditions apart "
            "from the metadata each one exposes."
        )


def build(name: str, tables: list[Table], level: str) -> Selector:
    if name == "lexical":
        return LexicalSelector(tables, level)
    if name == "claude":
        return ClaudeSelector()
    raise ValueError(f"unknown selector: {name}")
