"""The loaders must not let BigQuery autodetect a catalog table's schema.

01_setup.sql is the single definition of these tables: it sets the column
types and documents every column. load_table_from_json without an explicit
schema autodetects, and WRITE_TRUNCATE then replaces the declared schema with
the guess. That is how `certified` became STRING on a run where every value
was NULL, which broke 04_catalog.sql with a COALESCE type error, and how the
column descriptions were dropped on every single build.
"""
from datetime import datetime, timezone

from google.cloud import bigquery

from catalog import bq_write, collect_access, collect_aspects
from catalog import business_context as bc
from catalog.access import AccessRow


class FakeJob:
    def result(self):
        return None


class FakeTable:
    def __init__(self, schema):
        self.schema = schema


class FakeClient:
    """Records what the loader was asked to do."""

    def __init__(self, schema):
        self._schema = schema
        self.job_config = None
        self.table_id = None
        self.payload = None

    def get_table(self, table_id):
        self.table_id = table_id
        return FakeTable(self._schema)

    def load_table_from_json(self, payload, table_id, job_config=None):
        self.payload = payload
        self.table_id = table_id
        self.job_config = job_config
        return FakeJob()


DECLARED = [
    bigquery.SchemaField("dataset_id", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("certified", "BOOL", description="Signed off by the owner."),
]


def test_the_declared_schema_is_sent_with_the_load():
    client = FakeClient(DECLARED)
    n = bq_write.replace_rows(client, "p.meta.catalog_business_context", [{"a": 1}])
    assert n == 1
    assert client.job_config.schema == DECLARED
    assert client.job_config.write_disposition == "WRITE_TRUNCATE"


def test_column_descriptions_survive_the_load():
    client = FakeClient(DECLARED)
    bq_write.replace_rows(client, "p.meta.catalog_business_context", [])
    sent = {f.name: f.description for f in client.job_config.schema}
    assert sent["certified"] == "Signed off by the owner."


def test_the_schema_comes_from_the_table_being_written():
    client = FakeClient(DECLARED)
    bq_write.replace_rows(client, "p.meta.catalog_access", [])
    assert client.table_id == "p.meta.catalog_access"


def test_both_collectors_go_through_the_guarded_loader(cfg):
    for module, rows in (
        (collect_access, [AccessRow(level="dataset", principal="user:a@b.c", role="READER",
                                    dataset_id="sales_final", table_name=None,
                                    column_name=None, policy_tag=None)]),
        (collect_aspects, [bc.BusinessContext("sales_final", "bookings", owner="user:a@b.c")]),
    ):
        client = FakeClient(DECLARED)
        module.write(cfg, rows, client)
        assert client.job_config.schema == DECLARED, f"{module.__name__} autodetects"
        assert all("collected_at" in row for row in client.payload)
