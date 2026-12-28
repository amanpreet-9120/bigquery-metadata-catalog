"""The SQL files render for any valid config and parse as BigQuery SQL."""
import pytest
import sqlglot

from catalog import sql_render
from catalog.config import Config
from pathlib import Path

SAMPLE = Path(sql_render.SQL_DIR).parent / "sample_data" / "01_sample_tables.sql"


@pytest.mark.parametrize("path", sql_render.sql_files() + [SAMPLE], ids=lambda p: p.name)
def test_files_render_and_parse(path, cfg):
    text = sql_render.render(path.read_text(), cfg)
    assert "${" not in text
    for stmt in sql_render.statements(text):
        sqlglot.parse_one(stmt, read="bigquery")


def test_dataset_list_is_a_quoted_array(cfg):
    assert sql_render.values(cfg)["final_datasets"] == "['sales_final', 'ops_final']"


def test_unknown_placeholder_fails(cfg):
    with pytest.raises(KeyError):
        sql_render.render("SELECT ${nope}", cfg)


@pytest.mark.parametrize("bad", ["x`; DROP", "a b", "x'y"])
def test_config_rejects_names_that_could_change_the_sql(bad):
    with pytest.raises(ValueError):
        Config(project=bad, region="eu", catalog_dataset="meta", final_datasets=("d",))
    with pytest.raises(ValueError):
        Config(project="p", region="eu", catalog_dataset="meta", final_datasets=(bad,))


def test_catalog_only_reads_final_datasets(cfg):
    for name in ("02_tables.sql", "03_columns.sql"):
        text = sql_render.render((sql_render.SQL_DIR / name).read_text(), cfg)
        assert "IN UNNEST(['sales_final', 'ops_final'])" in text


JSON_FUNCTIONS = ("JSON_VALUE", "JSON_QUERY", "JSON_EXTRACT", "PARSE_JSON", "JSON_VALUE_ARRAY", "JSON_QUERY_ARRAY")


@pytest.mark.parametrize("path", sql_render.sql_files() + [SAMPLE], ids=lambda p: p.name)
def test_no_safe_prefix_on_a_json_function(path):
    """BigQuery rejects SAFE. on JSON functions at execution time, but sqlglot parses
    it happily, so test_files_render_and_parse passed while 02_tables.sql could not
    run at all. Parsing is not validity. This guards the one case that actually bit:
    use IF(STARTS_WITH(x, '"'), JSON_VALUE(x), x) to check the shape instead."""
    text = path.read_text().upper()
    for function in JSON_FUNCTIONS:
        assert f"SAFE.{function}" not in text, f"BigQuery will reject SAFE.{function}"


def test_every_catalog_table_is_rebuilt_not_patched():
    """The design claim is that the catalog is rebuilt from scratch each run and
    therefore cannot drift from the warehouse. That only holds if every table is
    CREATE OR REPLACE. 01_setup.sql used CREATE TABLE IF NOT EXISTS for two of
    them, so it was authoritative on the first build only: a schema damaged once
    stayed damaged forever, which is how a STRING `certified` survived a fix."""
    for path in sql_render.sql_files():
        # Comments are stripped first: this file explains the old behaviour in
        # prose, and a guard that cannot tell code from a comment is a nuisance.
        code = "\n".join(
            line.split("--")[0] for line in path.read_text().upper().splitlines()
        )
        assert "CREATE TABLE IF NOT EXISTS" not in code, (
            f"{path.name} creates a table that later runs will not correct"
        )


def test_a_semicolon_inside_a_string_does_not_split_a_statement():
    """The splitter used to split on every ';' and carry a comment promising the
    files kept semicolons out of strings. A gap message reading 'superseded by
    %s; drop it' cut a CREATE TABLE in half and failed with a tokenizer error
    pointing at an innocent line. A convention a later edit can break in silence
    is not a safeguard."""
    from catalog import sql_render

    out = sql_render.statements(
        "SELECT FORMAT('a; b') AS x FROM t; SELECT \"c; d\" AS y FROM u"
    )
    assert len(out) == 2, out
    assert "'a; b'" in out[0] and '"c; d"' in out[1]


def test_an_escaped_quote_inside_a_string_does_not_end_it():
    from catalog import sql_render

    out = sql_render.statements("SELECT 'O''Brien; esq' AS x; SELECT 1")
    assert len(out) == 2, out
    assert "O''Brien; esq" in out[0]
