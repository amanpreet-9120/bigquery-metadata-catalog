"""Reads the business-context aspect of every final table from Knowledge Catalog and writes
<catalog>.catalog_business_context. Tables without the aspect get an empty row, so the gap shows.

Needs: dataplex.entries.get (roles/dataplex.catalogViewer) and read access to the tables.
"""
from __future__ import annotations

from datetime import datetime, timezone

from google.api_core import exceptions
from google.cloud import bigquery, dataplex_v1
from google.protobuf.json_format import MessageToDict

from . import business_context as bc
from .config import Config


def collect(cfg: Config, bq: bigquery.Client | None = None) -> list[bc.BusinessContext]:
    bq = bq or bigquery.Client(project=cfg.project)
    catalog = dataplex_v1.CatalogServiceClient()
    key = bc.aspect_key(cfg.project, cfg.aspect_location, cfg.business_aspect_type)
    aspect_type = (
        f"projects/{cfg.project}/locations/{cfg.aspect_location}/aspectTypes/{cfg.business_aspect_type}"
    )
    out = []
    for dataset_id in cfg.final_datasets:
        for table in bq.list_tables(f"{cfg.project}.{dataset_id}"):
            name = bc.bigquery_entry_name(cfg.project, cfg.location, dataset_id, table.table_id)
            data = None
            try:
                entry = catalog.lookup_entry(request=dataplex_v1.LookupEntryRequest(
                    name=f"projects/{cfg.project}/locations/{cfg.location}",
                    entry=name,
                    view=dataplex_v1.EntryView.CUSTOM,
                    aspect_types=[aspect_type],
                ))
                aspect = entry.aspects.get(key)
                if aspect is not None:
                    data = MessageToDict(aspect._pb.data)
            except exceptions.NotFound:
                pass
            out.append(bc.from_aspect(dataset_id, table.table_id, data))
    return out


def write(cfg: Config, rows: list[bc.BusinessContext], bq: bigquery.Client | None = None) -> int:
    bq = bq or bigquery.Client(project=cfg.project)
    now = datetime.now(timezone.utc).isoformat()
    payload = [{**r.as_dict(), "collected_at": now} for r in rows]
    bq.load_table_from_json(
        payload,
        f"{cfg.project}.{cfg.catalog_dataset}.catalog_business_context",
        job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE"),
    ).result()
    return len(payload)
