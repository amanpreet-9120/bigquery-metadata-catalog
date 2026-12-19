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
    assert names == {"search_catalog", "describe_table"}


def test_describe_refuses_a_table_the_caller_cannot_read(server):
    out = server.describe_table("your-gcp-project.ops_final.vendor_payments")
    assert "error" in out


def test_describe_returns_columns_without_tagged_ones(server):
    out = server.describe_table("your-gcp-project.sales_final.customers")
    assert "email" not in json.dumps(out["columns"])
    assert out["columns_hidden_by_policy"] == 2
