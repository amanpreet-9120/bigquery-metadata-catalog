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


def test_find_column_never_returns_a_tagged_column(server):
    """The point of the tool is finding a field when you do not know the table.
    That makes it the obvious way to go fishing for a column you are not
    allowed to see, so it searches only readable columns."""
    assert server.find_column("email") == []
    assert server.find_column("phone contact details") == []


def test_find_column_splits_identifiers(server):
    """Column names are snake_case, and \\W does not split on underscore, so the
    first version could not match booking_id with "booking" at all."""
    found = server.find_column("booking")
    assert any(c["column"] == "booking_id" for c in found)


def test_find_column_matches_whole_words(server):
    """The first version matched substrings, so "venue" found the column
    "revenue"."""
    assert server.find_column("venue") == []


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
    """vendor_payments and raw_leads are the two tables with gaps, and this
    caller can read neither, so a steward view must come back empty rather
    than revealing that two undocumented tables exist."""
    assert server.list_gaps() == []
