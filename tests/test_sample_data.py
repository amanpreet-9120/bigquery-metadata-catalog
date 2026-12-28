"""The committed sample files must match sample_data/warehouse.py.

They used to be written by hand and had already drifted: catalog_export.json
was missing status, venue_city and package, three columns 01_sample_tables.sql
creates. The evaluation was therefore scoring a warehouse that did not exist,
and nothing said so.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_the_committed_sample_files_match_the_definition():
    done = subprocess.run(
        [sys.executable, "-m", "scripts.gen_sample", "--check"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert done.returncode == 0, done.stdout + done.stderr


def test_the_warehouse_is_big_enough_to_need_a_catalog():
    """On five tables this evaluation showed the catalog making selection worse.
    The sample is deliberately past the size where names alone suffice, because
    a catalog demonstrated on four tables invites the obvious objection."""
    from sample_data import warehouse as W

    final = [t for t in W.TABLES if t["dataset"] in W.FINAL_DATASETS]
    assert len(final) >= 12, f"only {len(final)} final tables"


def test_the_sample_contains_the_problems_a_catalog_exists_to_solve():
    from sample_data import warehouse as W

    by_name = {t["name"]: t for t in W.TABLES}
    assert "not maintained" in (by_name["bookings_old"]["description"] or ""), (
        "the superseded table must say so: a matcher cannot tell, a reader can"
    )
    assert any(t.get("view") for t in W.TABLES), "an aggregated view is a confusable"
    assert any(not t.get("description") for t in W.TABLES), "something must be undocumented"
    tagged = [
        t["name"]
        for t in W.TABLES
        for c in t["columns"]
        if len(c) > 3 and c[3]
    ]
    assert len(set(tagged)) >= 3, "the permission demo should cover more than one table"


def test_every_final_table_has_an_owner_in_the_aspects_file():
    """The sample now documents the whole warehouse, so the catalog can be shown
    full as well as empty. A missing owner here is a silent hole in the demo."""
    from sample_data import warehouse as W

    missing = [
        f"{t['dataset']}.{t['name']}"
        for t in W.TABLES
        if t["dataset"] in W.FINAL_DATASETS and not (t.get("aspect") or {}).get("owner")
    ]
    assert not missing, missing


def test_staging_is_left_undocumented_on_purpose():
    """Staging is excluded by config, never reaches an agent, and documenting it
    would suggest it should. A deliberate blank is not a gap."""
    from sample_data import warehouse as W

    staging = [t for t in W.TABLES if t["dataset"] not in W.FINAL_DATASETS]
    assert staging, "the sample should still have a staging dataset"
    assert all(not (t.get("aspect") or {}) for t in staging)


def test_a_superseded_table_is_asked_to_be_dropped_not_documented():
    """Asking a team to describe the columns of a table they already replaced
    puts work in the queue that nobody should do."""
    from eval import conditions

    tables = conditions.load_tables(ROOT / "sample_data" / "catalog_export.json")
    old = next(t for t in tables if t.table_name == "bookings_old")
    assert old.gaps() == ["superseded by sales_final.bookings; drop it"]


def test_views_carry_their_column_descriptions():
    """CREATE VIEW ... AS SELECT has nowhere to put a column description, so
    every rebuild produced an undocumented object. In a real warehouse most of
    what analysts query is derived, so the base tables get described once and
    everything built on them starts blank again. BigQuery allows it only with
    an explicit column list before OPTIONS."""
    sql = (ROOT / "sample_data" / "01_sample_tables.sql").read_text()
    block = sql[sql.index("CREATE OR REPLACE VIEW"):]
    block = block[:block.index(";")]
    assert "OPTIONS (description =" in block.split("AS SELECT")[0], (
        "the view's own columns carry no descriptions"
    )
