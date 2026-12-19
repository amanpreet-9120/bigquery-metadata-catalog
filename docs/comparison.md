# Four ways to keep a BigQuery metadata catalog

Every team ends up choosing among the same four options. Most end up using two of them together.

## 1. A registry you keep by hand

A sheet or a table where someone writes down each table, what it means and who owns it.

- **Good:** quick to start, anyone can edit it, holds anything you want.
- **Bad:** it drifts the day someone adds a column or a table and forgets the sheet. Nothing tells
  you it is out of date. Access rules copied into it go stale quietly, which is worse than no list.
- **Cost:** nothing to run. The real cost is people's time, and it grows with every table.
- **Fits:** a handful of tables and one person who owns them.

## 2. Generated from INFORMATION_SCHEMA (this repo)

Descriptions and labels stay on the tables and columns in BigQuery. A scheduled job reads them
from `INFORMATION_SCHEMA` (TABLES, TABLE_OPTIONS, COLUMN_FIELD_PATHS) plus the IAM settings, and
writes one catalog table and a gap list.

- **Good:** it can't drift, because it is rebuilt from BigQuery itself. New tables show up on
  the next run, and anything missing a description or an owner lands on the gap list. Descriptions
  written once on the table also reach Gemini in BigQuery, Looker and anything else that reads them.
  An agent reads one small table instead of exploring the warehouse.
- **Bad:** it only knows what BigQuery knows. Business context (grain, certification, notes for
  agents) needs a home, which is option 3. Inherited project-level roles are not in the per-table
  view; the IAM report covers those.
- **Cost:** a few small metadata queries a day. INFORMATION_SCHEMA queries are billed like other
  queries but scan very little; a short daily run on a few hundred tables costs close to nothing.
- **Maintenance:** someone keeps descriptions current on the tables. The gap list tells them where.

## 3. Knowledge Catalog (formerly Dataplex Universal Catalog)

Google's managed catalog. BigQuery tables get entries automatically. Custom aspect types hold
structured business metadata such as owner, domain, grain and certification
(`knowledge_catalog/business_context_aspect.json`). It also has a business glossary, search, lineage
and data profiling.

- **Good:** managed, searchable in the console, typed fields with required ones enforced, and
  Gemini in BigQuery can use descriptions, overview aspects and glossary terms.
- **Bad:** another console for the team to learn, and some features carry their own pricing.
  Agents still need a simple, fast way to read it, which is why this repo copies the aspect into
  the catalog table.
- **Cost:** check current pricing for the features you turn on (metadata storage, search, profiling).
  Aspects on a few hundred tables are a small amount of metadata.
- **Fits:** the home for business context once more than one team writes it.

## 4. A semantic layer

Metrics, joins and business rules defined once (dbt metrics, LookML, Cube or a custom model) and
used by every tool and agent.

- **Good:** answers "how do we calculate revenue" in one place. An agent that queries through it
  gets the same numbers as the dashboards.
- **Bad:** more work to build and keep, and it covers the tables it models, not the whole warehouse.
- **Fits:** when wrong numbers from an agent would cost more than building the layer.

## What I'd pick for a small team on BigQuery

Option 2 as the backbone, so the catalog can't go stale. Option 3 only for business context that
BigQuery can't hold, attached as one aspect type. A semantic layer later, for the handful of metrics
that matter most, once agents start answering money questions. A hand-kept sheet only as the place
people write first drafts of descriptions, which then go onto the tables.

## How an AI agent should use it

- Search the catalog, then read one table's description before writing SQL. Don't hand the model
  the whole warehouse schema.
- Filter by the caller's access before anything reaches the model. A table or a column it can't
  read should not appear in its tools at all, so it can't write SQL against it or guess what it holds.
- Prefer certified tables, and say so when an answer relies on a table that has open gaps.
- Keep data values out of the catalog. It holds names and descriptions, not rows.
