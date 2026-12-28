"""Loads the sample tables and puts a contact_details policy tag on the customers email and phone columns.

    python -m sample_data.load --config config/catalog.json [--reader group:analysts@example.com]

Policy tags need billing enabled on the project. The optional --reader gets Fine-Grained Reader
on the tag, so you can show one caller seeing the columns and another not.
"""
from __future__ import annotations

import argparse
from pathlib import Path

from google.cloud import bigquery, datacatalog_v1
from google.iam.v1 import iam_policy_pb2, policy_pb2

from catalog import sql_render
from catalog.config import load

# Which columns go behind the contact_details tag, by table. It started as a
# set of column names on customers alone; the sample now tags columns on three
# tables, and a bare set of names would have tagged any column called "email"
# anywhere, which is the kind of thing that is fine until it is not.
TAGGED = {
    "sales_final.customers": {"email", "phone"},
    "ops_final.vendors": {"contact_email"},
    "ops_final.staff_shifts": {"hourly_rate"},
}


def _taxonomy_tag(cfg, ptm: datacatalog_v1.PolicyTagManagerClient) -> str:
    # Taxonomies live in a region; BigQuery needs the taxonomy in the same location as the dataset.
    parent = f"projects/{cfg.project}/locations/{cfg.region.lower()}"
    taxonomy = next((t for t in ptm.list_taxonomies(parent=parent) if t.display_name == "sensitivity"), None)
    if taxonomy is None:
        taxonomy = ptm.create_taxonomy(parent=parent, taxonomy=datacatalog_v1.Taxonomy(
            display_name="sensitivity",
            activated_policy_types=[datacatalog_v1.Taxonomy.PolicyType.FINE_GRAINED_ACCESS_CONTROL],
        ))
    tag = next((t for t in ptm.list_policy_tags(parent=taxonomy.name) if t.display_name == "contact_details"), None)
    if tag is None:
        tag = ptm.create_policy_tag(parent=taxonomy.name, policy_tag=datacatalog_v1.PolicyTag(
            display_name="contact_details", description="Customer email and phone."))
    return tag.name


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True)
    parser.add_argument("--reader", help="principal to grant Fine-Grained Reader on the tag")
    args = parser.parse_args()
    cfg = load(args.config)
    bq = bigquery.Client(project=cfg.project)

    text = (Path(__file__).parent / "01_sample_tables.sql").read_text()
    for stmt in sql_render.statements(sql_render.render(text, cfg)):
        bq.query(stmt, location=cfg.region).result()
    print("sample tables loaded")

    ptm = datacatalog_v1.PolicyTagManagerClient()
    tag = _taxonomy_tag(cfg, ptm)
    for table_key, columns in TAGGED.items():
        table = bq.get_table(f"{cfg.project}.{table_key}")
        schema = []
        for field in table.schema:
            if field.name in columns:
                field = bigquery.SchemaField(
                    field.name, field.field_type, mode=field.mode, description=field.description,
                    policy_tags=bigquery.PolicyTagList(names=[tag]),
                )
            schema.append(field)
        table.schema = schema
        bq.update_table(table, ["schema"])
        print(f"policy tag set on {table_key}: {', '.join(sorted(columns))}")

    if args.reader:
        policy = ptm.get_iam_policy(request=iam_policy_pb2.GetIamPolicyRequest(resource=tag))
        policy.bindings.append(policy_pb2.Binding(
            role="roles/datacatalog.categoryFineGrainedReader", members=[args.reader]))
        ptm.set_iam_policy(request=iam_policy_pb2.SetIamPolicyRequest(resource=tag, policy=policy))
        print(f"{args.reader} can read tagged columns")


if __name__ == "__main__":
    main()
