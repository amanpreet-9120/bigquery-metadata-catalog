"""The drafter must not let a literal value out, and must not write to the catalog."""
from catalog import draft


def test_every_kind_of_literal_is_removed():
    """Query history is one of the easiest places to leak customer data from,
    because it looks like metadata and gets handled like metadata."""
    sql = (
        "SELECT full_name FROM customers "
        "WHERE email = 'priya@example.com' AND phone = '+971501234567' "
        "AND account_id = 55213 AND balance > 12576.89 "
        "AND country = \"United Arab Emirates\" "
        "AND signed_on = DATE '2026-03-14'"
    )
    out = draft.redact_sql(sql)
    for secret in ("priya", "example.com", "971501234567", "55213",
                   "12576", "United Arab Emirates", "2026", "03", "14"):
        assert secret not in out, f"{secret!r} survived redaction"


def test_redaction_keeps_the_shape_that_makes_it_useful():
    """Stripping values must leave the columns, filters and joins, or the
    evidence is worthless and nobody will use the drafter."""
    out = draft.redact_sql(
        "SELECT c.country, SUM(b.contract_value) FROM bookings b "
        "JOIN customers c USING (customer_id) WHERE b.status = 'confirmed' "
        "GROUP BY c.country"
    )
    for kept in ("country", "contract_value", "bookings", "customers",
                 "JOIN", "customer_id", "status", "GROUP BY"):
        assert kept in out


def test_a_quote_inside_a_string_does_not_break_out():
    """An escaped quote is the classic way a redactor leaks the next value."""
    out = draft.redact_sql("WHERE name = 'O''Brien' AND ssn = '123-45-6789'")
    assert "Brien" not in out and "6789" not in out


def test_the_prompt_carries_no_values_and_asks_for_uncertainty():
    ev = draft.evidence_for(
        {"full_name": "p.sales_final.bookings", "table_type": "BASE TABLE",
         "columns": [{"name": "event_date", "type": "DATE"},
                     {"name": "booked_at", "type": "TIMESTAMP"}],
         "queries_30d": 40, "distinct_callers_30d": 7, "gaps": ["no grain"]},
        [draft.redact_sql("SELECT * FROM bookings WHERE status = 'confirmed'")],
    )
    text = draft.prompt(ev)
    assert "confirmed" not in text
    assert "unclear" in text
    assert "do not propose an owner" in text.lower(), (
        "usage says who queries a table, never who is answerable for it"
    )


def test_the_drafter_cannot_write_to_the_catalog():
    """A catalog that fills itself with plausible guesses is worse than an empty
    one: an empty catalog is correctly distrusted, a confident one is not."""
    source = (draft.__file__,)
    text = open(source[0], encoding="utf-8").read()
    for writer in ("replace_rows", "insert_rows", "load_table_from", "update_aspects"):
        assert writer not in text, f"draft.py must not call {writer}"


def test_table_names_survive_but_their_values_do_not():
    """Redacting the digits in `catalog-demo-19514.x.y` hid nothing and made the
    evidence unreadable. A backticked name is where the data lives, not data."""
    out = draft.redact_sql(
        "SELECT vendor_name FROM `catalog-demo-19514.ops_final.vendor_payments` "
        "WHERE vendor_name = 'Bloom and Co' AND amount > 55213"
    )
    assert "`catalog-demo-19514.ops_final.vendor_payments`" in out
    assert "Bloom" not in out and "55213" not in out


def test_a_backtick_inside_a_string_cannot_smuggle_a_value_out():
    """Strings are killed before identifiers are parked, so a stray backtick in
    a value cannot make the identifier rule carry part of it through."""
    out = draft.redact_sql(
        "SELECT a FROM `p.d.t` WHERE note = 'migrated from the `priya-test` box'"
    )
    assert "priya" not in out and "migrated" not in out
    assert "`p.d.t`" in out


def test_more_than_ten_identifiers_are_all_restored():
    """The placeholder index is spelled in letters; spelled in digits the
    numeric rule eats it and the identifiers never come back."""
    names = [f"`p.d.t{i}`" for i in range(12)]
    out = draft.redact_sql("SELECT * FROM " + ", ".join(names) + " WHERE x = 9")
    for name in names:
        assert name in out, f"{name} was not restored"
    assert "= ?" in out


def test_usage_counts_only_what_a_person_ran():
    """A pipeline references the tables it maintains on every run. Counting its
    statements ranks the tables the pipeline touches, not the ones people use;
    our own build and loader did exactly that before this filter existed."""
    from catalog import usage
    assert "statement_type = 'SELECT'" in usage._SQL
    assert "statement_type = 'SELECT'" in draft._QUERY_SQL
