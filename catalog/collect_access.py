"""Reads dataset access lists, table IAM policies and policy tag IAM policies for the final
datasets and writes them to <catalog>.catalog_access.

Needs: bigquery.datasets.get, bigquery.tables.getIamPolicy and datacatalog.taxonomies.get
(roles/bigquery.metadataViewer plus roles/datacatalog.viewer cover it), and permission to write
to the catalog dataset.
"""
from __future__ import annotations

from datetime import datetime, timezone

from google.cloud import bigquery, datacatalog_v1
from google.iam.v1 import iam_policy_pb2

from . import access
from .config import Config


def _dataset_entries(ds: bigquery.Dataset) -> list[dict]:
    return [
        {"role": e.role, "entity_type": e.entity_type, "entity_id": e.entity_id}
        for e in ds.access_entries
    ]


def _tagged_columns(client: bigquery.Client, cfg: Config) -> list[dict]:
    sql = f"""
        SELECT table_schema AS dataset_id, table_name, field_path, policy_tags
        FROM `{cfg.project}.region-{cfg.region}.INFORMATION_SCHEMA.COLUMN_FIELD_PATHS`
        WHERE table_schema IN UNNEST(@datasets) AND ARRAY_LENGTH(policy_tags) > 0
    """
    job = client.query(sql, job_config=bigquery.QueryJobConfig(query_parameters=[
        bigquery.ArrayQueryParameter("datasets", "STRING", list(cfg.final_datasets)),
    ]))
    return [dict(r.items()) for r in job.result()]


def collect(cfg: Config, client: bigquery.Client | None = None) -> list[access.AccessRow]:
    client = client or bigquery.Client(project=cfg.project)
    rows: list[access.AccessRow] = []

    for dataset_id in cfg.final_datasets:
        ds = client.get_dataset(f"{cfg.project}.{dataset_id}")
        rows += access.dataset_rows(dataset_id, _dataset_entries(ds))
        for table in client.list_tables(ds):
            policy = client.get_iam_policy(table.reference)
            bindings = [{"role": b["role"], "members": list(b["members"])} for b in policy.bindings]
            rows += access.table_rows(dataset_id, table.table_id, bindings)

    columns = _tagged_columns(client, cfg)
    tags = {t for c in columns for t in c["policy_tags"]}
    if tags:
        ptm = datacatalog_v1.PolicyTagManagerClient()
        names, bindings = {}, {}
        for tag in tags:
            names[tag] = ptm.get_policy_tag(name=tag).display_name
            policy = ptm.get_iam_policy(request=iam_policy_pb2.GetIamPolicyRequest(resource=tag))
            bindings[tag] = [{"role": b.role, "members": list(b.members)} for b in policy.bindings]
        rows += access.policy_tag_rows(columns, names, bindings)
    return rows


def write(cfg: Config, rows: list[access.AccessRow], client: bigquery.Client | None = None) -> int:
    client = client or bigquery.Client(project=cfg.project)
    now = datetime.now(timezone.utc).isoformat()
    payload = [{**r.as_dict(), "collected_at": now} for r in rows]
    job = client.load_table_from_json(
        payload,
        f"{cfg.project}.{cfg.catalog_dataset}.catalog_access",
        job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE"),
    )
    job.result()
    return len(payload)
