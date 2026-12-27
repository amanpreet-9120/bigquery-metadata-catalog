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


class TestFindAspect:
    """Dataplex keys an entry's aspects map by project NUMBER, not project ID.

    The collector built the key from cfg.project, which holds the id, so the
    lookup never matched. Nothing raised: every table was simply recorded with
    no owner, no grain and no certification, which is the entire content the
    catalog exists to carry. A silent empty column is the worst failure mode
    here, so it gets a test.
    """

    LOCATION = "global"
    TYPE = "business-context"

    def test_an_aspect_keyed_by_project_number_is_found(self):
        aspects = {"3333694659.global.business-context": "the aspect"}
        assert bc.find_aspect(aspects, self.LOCATION, self.TYPE) == "the aspect"

    def test_an_aspect_keyed_by_project_id_is_found_too(self):
        aspects = {"catalog-demo-19514.global.business-context": "the aspect"}
        assert bc.find_aspect(aspects, self.LOCATION, self.TYPE) == "the aspect"

    def test_another_aspect_type_is_not_mistaken_for_it(self):
        aspects = {"3333694659.global.something-else": "wrong one"}
        assert bc.find_aspect(aspects, self.LOCATION, self.TYPE) is None

    def test_the_same_type_in_another_location_is_not_matched(self):
        aspects = {"3333694659.us.business-context": "wrong location"}
        assert bc.find_aspect(aspects, self.LOCATION, self.TYPE) is None

    def test_it_is_picked_out_from_among_the_aspects_bigquery_adds(self):
        aspects = {
            "dataplex-types.global.schema": "schema aspect",
            "dataplex-types.global.bigquery-table": "table aspect",
            "3333694659.global.business-context": "ours",
        }
        assert bc.find_aspect(aspects, self.LOCATION, self.TYPE) == "ours"

    def test_no_aspect_at_all_is_not_an_error(self):
        assert bc.find_aspect({}, self.LOCATION, self.TYPE) is None
