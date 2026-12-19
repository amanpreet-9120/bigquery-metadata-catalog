from catalog import business_context as bc


def test_missing_aspect_gives_empty_row_with_gaps():
    ctx = bc.from_aspect("sales_final", "customers", None)
    assert ctx.owner is None
    assert bc.problems(ctx) == ["no owner", "grain not stated"]


def test_certified_needs_owner_and_cadence_must_be_known():
    ctx = bc.from_aspect("d", "t", {"certified": True, "grain": "one row per day", "refresh_cadence": "often"})
    assert "certified without an owner" in bc.problems(ctx)
    assert "unknown refresh cadence 'often'" in bc.problems(ctx)


def test_aspect_type_fields_match_the_template():
    import json
    from pathlib import Path
    template = json.loads((Path(__file__).parent.parent / "knowledge_catalog" / "business_context_aspect.json").read_text())
    assert tuple(f["name"] for f in template["recordFields"]) == bc.FIELDS


def test_entry_name_for_bigquery_table():
    name = bc.bigquery_entry_name("p", "eu", "sales_final", "bookings")
    assert name == ("projects/p/locations/eu/entryGroups/@bigquery/entries/"
                    "bigquery.googleapis.com/projects/p/datasets/sales_final/tables/bookings")
