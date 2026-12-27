"""Replace a catalog table's rows without replacing its schema.

`load_table_from_json` with no `schema=` autodetects, and under WRITE_TRUNCATE
that guess then REPLACES the table definition that 01_setup.sql created. Two
things were lost every build:

  * Types. A column that happens to be all NULL in one run autodetects as
    STRING. `certified` did exactly that, so 04_catalog.sql failed with
    "No matching signature for function COALESCE / Argument types: STRING,
    BOOL" the first time this was pointed at a real project.
  * Column descriptions. 01_setup.sql documents every column, and autodetect
    silently dropped all of them. In a tool whose entire purpose is keeping
    column documentation, quietly deleting its own is the worse of the two.

So the schema is read back from the table 01_setup.sql created and handed to
the load job. That keeps one definition of these tables, in the SQL, rather
than a second one in Python that can drift away from it.
"""
from __future__ import annotations

from google.cloud import bigquery


def replace_rows(client: bigquery.Client, table_id: str, payload: list[dict]) -> int:
    """Truncate `table_id` and load `payload`, keeping the table's declared schema."""
    schema = client.get_table(table_id).schema
    client.load_table_from_json(
        payload,
        table_id,
        job_config=bigquery.LoadJobConfig(
            write_disposition="WRITE_TRUNCATE",
            schema=schema,
        ),
    ).result()
    return len(payload)
