"""Properties the evaluation has to hold to be worth quoting.

The numbers it produces are allowed to be unflattering. What they are not
allowed to be is an artefact: of a question whose answer does not exist, of a
condition that leaks the answer, or of a scorer that prefers short documents.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from eval.conditions import LEVELS, load_tables
from eval.select import LexicalSelector, terms

ROOT = Path(__file__).resolve().parent.parent
EXPORT = ROOT / "sample_data" / "catalog_export.json"
QUESTIONS = ROOT / "eval" / "questions.yaml"


@pytest.fixture(scope="module")
def tables():
    return load_tables(EXPORT)


@pytest.fixture(scope="module")
def questions():
    return yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))


def test_every_question_names_a_table_that_exists(tables, questions):
    # A question whose answer is not in the warehouse can never be got right,
    # so it would drag every condition down equally and look like a finding.
    known = {t.short_name for t in tables}
    for q in questions:
        assert q["answer"] in known, f"{q['id']} expects {q['answer']}, which is not in the export"


def test_every_question_has_an_id_and_a_reason(questions):
    ids = [q["id"] for q in questions]
    assert len(ids) == len(set(ids))
    for q in questions:
        assert q.get("why"), f"{q['id']} has no stated reason, so the answer cannot be checked"


def test_the_set_covers_more_than_one_table(tables, questions):
    # If most answers were the same table, a selector that always guessed it
    # would score well and the measurement would mean nothing.
    answers = {q["answer"] for q in questions}
    assert len(answers) >= 3
    most_common = max(sum(1 for q in questions if q["answer"] == a) for a in answers)
    assert most_common < len(questions) * 0.75, "one table answers too much of the set"


def test_conditions_are_strictly_nested(tables):
    # Each level must add to the one before and never remove, or a difference
    # between runs could come from something being taken away. Written over
    # consecutive pairs rather than unpacking the levels by name, so adding a
    # level extends the guarantee instead of breaking the test.
    for t in tables:
        for earlier, later in zip(LEVELS, LEVELS[1:]):
            before, after = t.text(earlier), t.text(later)
            assert len(after) >= len(before), f"{t.short_name}: {later} is shorter than {earlier}"
            for line in before.splitlines():
                assert line in after, f"{t.short_name}: {later} dropped {line!r}"


def test_the_verified_queries_are_not_the_test_questions(tables, questions):
    """The fourth level is the easy one to fake.

    If a table's verified queries restate the evaluation's own questions, the
    selector matches a question to a copy of itself, the level scores near
    perfectly and the measurement is worthless. The verified queries are meant
    to be what a team had already answered, written from each table's purpose.
    """
    asked = {q["question"].strip().lower().rstrip("?") for q in questions}
    for t in tables:
        for query in t.golden_queries or ():
            phrasing = query["question"].strip().lower().rstrip("?")
            assert phrasing not in asked, (
                f"{t.short_name} has a verified query that is test question {phrasing!r}"
            )


def test_a_question_is_not_answerable_from_its_own_table_name(tables, questions):
    # Checked against the EXPECTED table only, and only at the names level.
    #
    # A question that repeats its table's name is answerable before any
    # metadata is read, so it inflates the names-only baseline and makes the
    # catalog look useless by comparison. Two questions did exactly that,
    # asking about margin by month when the table is called v_monthly_margin,
    # and the baseline was three points higher than it deserved.
    #
    # Overlap with a DIFFERENT table is not checked here, because that is the
    # trap this set is built around: the monthly view's description mentions
    # cancelled bookings, so a question about cancelled bookings matches it
    # strongly and the view cannot answer it. That confusion is the finding,
    # not a flaw.
    by_name = {t.short_name: t for t in tables}
    for q in questions:
        q_terms = set(terms(q["question"]))
        doc = set(terms(by_name[q["answer"]].text("names")))
        overlap = len(q_terms & doc) / max(1, len(q_terms))
        assert overlap < 0.8, (
            f"{q['id']} is answerable from the name {q['answer']} alone (overlap {overlap:.2f})"
        )


def test_the_scorer_does_not_simply_prefer_the_shortest_table(tables, questions):
    # The first version of the selector divided by the square root of document
    # length and the shortest entry in the warehouse won six questions it had
    # no business winning. BM25 damps length against the average instead. If
    # this ever fails again, the result is the scorer, not the metadata.
    shortest = min(tables, key=lambda t: len(t.text("catalog")))
    selector = LexicalSelector(tables, "catalog")
    picks = [selector.choose(q["question"], tables, "catalog").table for q in questions]
    assert picks.count(shortest.short_name) < len(questions) * 0.4


def test_results_are_deterministic(tables, questions):
    runs = []
    for _ in range(2):
        selector = LexicalSelector(tables, "catalog")
        runs.append([selector.choose(q["question"], tables, "catalog").table for q in questions])
    assert runs[0] == runs[1]
