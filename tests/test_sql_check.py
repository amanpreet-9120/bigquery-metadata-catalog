"""The check must catch what the evaluation shows an agent actually gets wrong,
and must not become a source of noise, which is how checks get ignored."""
import pytest

from mcp_server import filtering, sql_check

ANALYSTS = {"group:analysts@example.com"}
FINANCE = {"group:finance@example.com", "group:analysts@example.com"}


def levels(findings, level):
    return [f["message"] for f in findings if f["level"] == level]


def test_a_superseded_table_is_flagged(rows):
    """bookings_old steals a question in the evaluation purely because its name
    matches. It runs fine and answers with 2025 data, which is the dangerous
    kind of wrong: nothing about the result says it is stale."""
    out = sql_check.check("SELECT * FROM sales_final.bookings_old", rows, ANALYSTS)
    assert any("superseded by" in m for m in levels(out, sql_check.WARNING))


def test_the_wrong_date_column_is_flagged(rows):
    """bookings has an event date and a booked-at time. 'How many in November'
    means different things depending which you pick, and picking wrong returns
    a confident number with no error."""
    out = sql_check.check(
        "SELECT COUNT(*) FROM sales_final.bookings WHERE booked_at > '2026-01-01'",
        rows, ANALYSTS,
    )
    assert any("preferred date column is event_date" in m
               for m in levels(out, sql_check.WARNING))


def test_the_preferred_date_column_is_not_flagged(rows):
    """A check that fires on correct queries is one people switch off."""
    out = sql_check.check(
        "SELECT COUNT(*) FROM sales_final.bookings WHERE event_date > '2026-01-01'",
        rows, ANALYSTS,
    )
    assert levels(out, sql_check.WARNING) == []
    assert levels(out, sql_check.ERROR) == []


def test_a_policy_tagged_column_is_an_error(rows):
    out = sql_check.check("SELECT email FROM sales_final.customers", rows, ANALYSTS)
    assert any("policy tag" in m for m in levels(out, sql_check.ERROR))


def test_a_forbidden_column_is_reported_once(rows):
    """It is excluded from the readable columns too, so the naive version
    reported it as forbidden AND as unknown. Two findings for one mistake
    reads as two mistakes."""
    out = sql_check.check("SELECT email FROM sales_final.customers", rows, ANALYSTS)
    assert len([m for m in levels(out, sql_check.ERROR) + levels(out, sql_check.WARNING)
                if "email" in m]) == 1


def test_a_table_you_cannot_read_reads_the_same_as_one_that_does_not_exist(rows):
    """Otherwise the check is a way to find out which tables exist."""
    hidden = sql_check.check("SELECT * FROM ops_final.vendor_payments", rows, ANALYSTS)
    absent = sql_check.check("SELECT * FROM ops_final.no_such_table", rows, ANALYSTS)
    assert levels(hidden, sql_check.ERROR)[0].replace("vendor_payments", "X") == \
           levels(absent, sql_check.ERROR)[0].replace("no_such_table", "X")


def test_the_same_table_is_fine_for_someone_entitled_to_it(rows):
    out = sql_check.check(
        "SELECT SUM(amount) FROM ops_final.vendor_payments", rows, FINANCE)
    assert levels(out, sql_check.ERROR) == []


def test_not_for_is_a_note_not_a_warning(rows):
    """It is true of every query against the table, so as a warning it cries
    wolf and the reader learns to skim past warnings."""
    out = sql_check.check("SELECT COUNT(*) FROM sales_final.customers", rows, ANALYSTS)
    assert any("cannot answer" in m for m in levels(out, sql_check.NOTE))
    assert not any("cannot answer" in m for m in levels(out, sql_check.WARNING))


def test_an_unparseable_query_fails_cleanly(rows):
    out = sql_check.check("SELEKT FROM WHERE", rows, ANALYSTS)
    assert out and out[0]["level"] == sql_check.ERROR


def test_nothing_in_the_checker_can_run_a_query():
    """It is a lint. The moment it can execute, it is a second data path with
    none of the review the first one had."""
    text = open(sql_check.__file__, encoding="utf-8").read()
    for runner in ("google.cloud", "client.query", "Client(", ".result()"):
        assert runner not in text, f"sql_check must not reference {runner}"
