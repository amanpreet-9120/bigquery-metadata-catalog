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
    # Asserted as absence rather than an exact list: the sample warehouse grows,
    # and a pinned list fails for the wrong reason every time a column is added.
    names = [c["name"] for c in seen["columns"]]
    assert "email" not in names and "phone" not in names
    assert "customer_id" in names and "country" in names
    assert seen["columns_hidden_by_policy"] == 2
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


class TestVerifiedQueries:
    """A verified query names columns in its SQL, so it is a leak path.

    readable_columns() withholds a policy-tagged column's name. A verified
    query whose SQL selects that column hands the name straight back, with a
    worked example of how to query it. The query has to be filtered by the
    same rule as the columns.
    """

    ROW = {
        "full_name": "p.sales_final.customers",
        "columns": [
            {"name": "customer_id", "data_type": "STRING"},
            {"name": "country", "data_type": "STRING"},
            {"name": "email", "data_type": "STRING", "policy_tags": ["contact_details"]},
        ],
        "access": [
            {"level": "dataset", "principal": "group:analysts@example.com",
             "role": "READER", "column_name": None, "policy_tag": None},
            {"level": "policy_tag", "principal": "user:owner@example.com",
             "role": "fineGrainedReader", "column_name": "email",
             "policy_tag": "contact_details"},
        ],
        "golden_queries": [
            {"question": "How many customers are in each country?",
             "sql": "SELECT country, COUNT(*) FROM sales_final.customers GROUP BY country"},
            {"question": "Give me the contact details for customers in a country.",
             "sql": "SELECT customer_id, email FROM sales_final.customers WHERE country = @country"},
        ],
    }

    ANALYST = {"group:analysts@example.com"}
    OWNER = {"user:owner@example.com", "group:analysts@example.com"}

    def test_a_query_naming_a_hidden_column_is_withheld(self):
        shown = filtering.readable_golden_queries(self.ROW, self.ANALYST)
        assert [q["question"] for q in shown] == ["How many customers are in each country?"]

    def test_the_hidden_column_name_appears_nowhere_in_the_description(self):
        described = filtering.describe(self.ROW, self.ANALYST)
        import json as _json
        assert "email" not in _json.dumps(described)

    def test_a_caller_who_holds_the_tag_sees_both(self):
        shown = filtering.readable_golden_queries(self.ROW, self.OWNER)
        assert len(shown) == 2

    def test_a_table_with_nothing_hidden_keeps_every_query(self):
        row = dict(self.ROW, columns=[{"name": "country", "data_type": "STRING"}])
        assert len(filtering.readable_golden_queries(row, self.ANALYST)) == 2

    def test_a_substring_match_does_not_withhold_a_safe_query(self):
        """'email' inside 'email_opt_in' must not hide a query about the latter."""
        row = dict(
            self.ROW,
            columns=[
                {"name": "country", "data_type": "STRING"},
                {"name": "email", "data_type": "STRING", "policy_tags": ["contact_details"]},
            ],
            golden_queries=[
                {"question": "How many customers opted in?",
                 "sql": "SELECT COUNT(*) FROM sales_final.customers WHERE email_opt_in"},
            ],
        )
        assert len(filtering.readable_golden_queries(row, self.ANALYST)) == 1
