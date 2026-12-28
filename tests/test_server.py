"""The MCP tools answer from a catalog file and keep to the caller's access."""
import asyncio
import importlib
import json

import pytest

from tests.conftest import ROOT


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("CATALOG_FILE", str(ROOT / "sample_data" / "catalog_export.json"))
    monkeypatch.setenv("CATALOG_CALLER", "sam@example.com")
    monkeypatch.delenv("CATALOG_CONFIG", raising=False)
    import mcp_server.server as mod
    mod = importlib.reload(mod)
    monkeypatch.setattr(mod.filtering, "principals_for",
                        lambda caller, mapping: {"user:sam@example.com", "group:analysts@example.com"})
    return mod


def test_tools_are_listed(server):
    names = {t.name for t in asyncio.run(server.server.list_tools())}
    assert names == {
        "search_catalog",
        "describe_table",
        "list_gaps",
        "find_column",
        "explain_access",
    }


def test_describe_refuses_a_table_the_caller_cannot_read(server):
    out = server.describe_table("your-gcp-project.ops_final.vendor_payments")
    assert "error" in out


def test_describe_returns_columns_without_tagged_ones(server):
    out = server.describe_table("your-gcp-project.sales_final.customers")
    assert "email" not in json.dumps(out["columns"])
    assert out["columns_hidden_by_policy"] == 2


TAGGED_COLUMNS = {"email", "phone", "contact_email", "hourly_rate"}


def test_find_column_never_returns_a_tagged_column(server):
    """The point of the tool is finding a field when you do not know the table.
    That makes it the obvious way to go fishing for a column you are not
    allowed to see, so it searches only readable columns.

    Asserted as "no tagged column comes back" rather than "nothing comes back":
    campaigns.channel is described as "search, social, email or print", so a
    search for email legitimately matches a column that is not protected. The
    rule is about what is withheld, not about returning nothing.
    """
    for query in ("email", "phone contact details", "hourly rate pay"):
        found = {c["column"] for c in server.find_column(query, limit=25)}
        assert not (found & TAGGED_COLUMNS), f"{query!r} surfaced {found & TAGGED_COLUMNS}"


def test_find_column_splits_identifiers(server):
    """Column names are snake_case, and \\W does not split on underscore, so the
    first version could not match booking_id with "booking" at all."""
    found = server.find_column("booking")
    assert any(c["column"] == "booking_id" for c in found)


def test_find_column_matches_whole_words(server):
    """The first version matched substrings, so "venue" found "revenue"."""
    found = {c["column"] for c in server.find_column("venue", limit=25)}
    assert "venue_city" in found, "should still match the column that is about venues"
    assert "revenue" not in found, "substring match is back"


def test_explain_access_says_why_a_table_is_readable(server):
    out = server.explain_access("your-gcp-project.sales_final.customers")
    assert out["readable_because"], "should name the grant that lets the caller in"
    assert out["columns_withheld"] == 2


def test_explain_access_does_not_name_withheld_columns(server):
    """It reports a count and the policy tags, never the column names. The tag
    is what you would ask to be granted; the column name is the thing being
    protected."""
    out = server.explain_access("your-gcp-project.sales_final.customers")
    assert "email" not in json.dumps(out)
    assert "phone" not in json.dumps(out)


def test_explain_access_hides_the_existence_of_unreadable_tables(server):
    """There is deliberately no "why can I not read X": answering that would
    confirm X exists, making this a way to enumerate what is hidden. It gives
    the same answer as describe_table does for a table you cannot see."""
    out = server.explain_access("your-gcp-project.ops_final.vendor_payments")
    assert "error" in out


def test_list_gaps_only_covers_tables_the_caller_can_read(server):
    """A steward view is still a view, so it shows only the caller's tables.

    vendor_payments is finance-only and staff_shifts is ops-only, both by table
    level IAM that narrows the dataset grant. Both have gaps. Neither may
    appear here, or the tool becomes a way to learn that tables you cannot read
    exist and are undocumented.
    """
    listed = {g["table"].rsplit(".", 1)[-1] for g in server.list_gaps(limit=100)}
    assert listed, "this caller can read several tables that do have gaps"
    assert "vendor_payments" not in listed
    assert "staff_shifts" not in listed
