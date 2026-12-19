from mcp_server import filtering

ANALYST = {"user:sam@example.com", "group:analysts@example.com"}
CRM = {"user:lee@example.com", "group:analysts@example.com", "group:crm-team@example.com"}


def test_search_hides_tables_the_caller_cannot_read(rows):
    names = [h["table"] for h in filtering.search(rows, "vendor payments booking", ANALYST)]
    assert not any("vendor_payments" in n for n in names)
    finance = {"group:finance@example.com"}
    assert any("vendor_payments" in h["table"] for h in filtering.search(rows, "vendor payments", finance))


def test_tagged_columns_hidden_without_fine_grained_reader(rows):
    customers = next(r for r in rows if r["table_name"] == "customers")
    seen = filtering.describe(customers, ANALYST)
    assert [c["name"] for c in seen["columns"]] == ["customer_id", "country"]
    assert seen["columns_hidden_by_policy"] == 2
    assert {c["name"] for c in filtering.describe(customers, CRM)["columns"]} >= {"email", "phone"}


def test_certified_table_ranks_first_on_equal_score():
    a = {"full_name": "p.d.a", "table_name": "orders_a", "certified": False, "access": []}
    b = {"full_name": "p.d.b", "table_name": "orders_b", "certified": True, "access": []}
    grant = [{"level": "dataset", "principal": "user:x@example.com"}]
    a["access"] = b["access"] = grant
    hits = filtering.search([a, b], "orders", {"user:x@example.com"})
    assert [h["table"] for h in hits] == ["p.d.b", "p.d.a"]


def test_no_match_returns_nothing(rows):
    assert filtering.search(rows, "zzz", ANALYST) == []


def test_principals_for_service_account_and_groups():
    p = filtering.principals_for("agent@proj.iam.gserviceaccount.com",
                                 {"agent@proj.iam.gserviceaccount.com": ["group:analysts@example.com"]})
    assert p == {"serviceAccount:agent@proj.iam.gserviceaccount.com", "group:analysts@example.com"}
