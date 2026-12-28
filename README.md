# BigQuery metadata catalog

Owner, grain and business context held in Google Knowledge Catalog, joined to everything
BigQuery already knows about itself, and served to an AI agent over MCP as the person asking
rather than as the service account.

**It also measures whether any of that helps an agent, and the answer turned out to depend on
how big the warehouse is.** Fifteen questions with a known right answer, one selector, only the
metadata changing. The same test, on two sizes of the same warehouse:

| what the agent can see | 5 tables | 17, undocumented | 17, fully documented |
|---|---|---|---|
| table and column names only | 9 / 15 | 7 / 15 | 7 / 15 |
| plus descriptions | 8 / 15 | 8 / 15 | 7 / 15 |
| plus owner, grain, certification | 8 / 15 | 9 / 15 | 7 / 15 |
| plus verified queries | 9 / 15 | 8 / 15 | 7 / 15 |

Names alone fall away as the warehouse grows: 9 right on five tables, 7 on seventeen. A catalog
is worth building at the point where names stop being enough, and that point is a property of the
warehouse, not of the catalog.

**Then the warehouse was documented properly** -- every final table given an owner, a grain, a
preferred date column, join hints and a note on what it cannot answer -- **and every level
collapsed to 7.** A warehouse with no business context and a warehouse documented by hand are
worth exactly the same to this selector.

The reason is BM25, which divides a table's score by the length of its entry so a long document
cannot win on bulk. **So documenting a table well pushes it down the ranking.** Isolated on a
single case: adding a true date hint and join hint to `bookings`, fourteen words, cost it a
question it had been getting right; remove the two lines and it wins again.

A model reading the same entry is unaffected, because length is not evidence to a reader. **The
retrieval method matters more than the richness of the metadata**, and a team documenting a
warehouse behind a lexical catalog is being punished for the work.
[The detail](#does-the-catalog-change-which-table-the-agent-picks).

One place that lists every final table and view, what it means, who owns it, who can read it
and what is still missing. Everything is rebuilt from `INFORMATION_SCHEMA`, dataset access and
table IAM, so it cannot drift away from the warehouse.

Runs on sample data for an invented events company. Nothing here needs a key to read.

## What it builds

| Object | What it holds |
|---|---|
| `meta.catalog` | One row per final table or view: description, owner, domain, grain, refresh, certified, columns (with descriptions and policy tags), access grants and gaps |
| `meta.catalog_gaps` | Tables with no description, columns with no description, no owner or no access grants |
| `meta.catalog_tables`, `meta.catalog_columns` | Generated from `INFORMATION_SCHEMA` (TABLES, TABLE_OPTIONS, VIEWS, COLUMN_FIELD_PATHS) |
| `meta.catalog_access` | Dataset access lists, table IAM policies and Fine-Grained Reader on policy tags |
| `meta.catalog_business_context` | The business-context aspect from Knowledge Catalog |

Descriptions stay on the tables and columns themselves. The catalog only collects them, so a
description written once also reaches Gemini in BigQuery and any BI tool that reads it.

## How it fits together

```
BigQuery INFORMATION_SCHEMA ─┐
Dataset access + table IAM ──┼─> catalog.build (daily) ─> meta.catalog ─> MCP server ─> AI agent
Policy tag readers ──────────┤                          └> meta.catalog_gaps ─> owners
Knowledge Catalog aspect ────┘
```

## Does the catalog change which table the agent picks?

```
python3 -m eval.run
```

Fifteen questions a person would really ask this warehouse, each with the table that should
answer it, run four times over the same questions and the same selector, changing only how
much the agent is told. The scores are in the table at the top of this page, and they are the
only copy of them here: a number that appears twice is a number that goes stale once.

Richer metadata makes it worse, and the reason matters more than the number. The selector that
produces this table matches words rather than reading them. The monthly margin view's
description says it excludes cancelled bookings, so "how many bookings were cancelled" matches
it strongly, and that view cannot answer the question at all. Names alone never create that
confusion, because names say less.

The fields that would fix it are already in the catalog: the grain, and the fact that the thing
is a view and already aggregated. Both need interpreting rather than matching, so they help a
model and do nothing for a term scorer.

Which gives the practical question for any team that has built one. Is your agent choosing
tables by similarity or by reading them? If it is similarity, more description may be making
selection worse, and nobody would notice, because nothing fails. `--selector claude` measures
the other half.

The fourth row adds verified queries: questions a team has already answered against a table,
stored with the SQL that answered them. They recover one question and break none, which is a
real effect and a modest one. They do not rescue the six that are pulled to the margin view,
because a verified query adds a table's own vocabulary and does not remove another table's.

That row is the easy one to fake, so two things about it. The verified queries were written
from each table's stated purpose and its own columns, before looking at which questions the
other levels get wrong, and were not revised afterwards to improve the number: had they
restated the test questions, the selector would match each question to a copy of itself and the
level would score near perfectly while measuring nothing. A test asserts they are not
restatements. And because a verified query's SQL names columns, one that selects a
policy-tagged column would hand an unauthorised caller the column name and a worked example of
how to use it; such a query is dropped whole for that caller rather than redacted.

The questions live in [eval/questions.yaml](eval/questions.yaml) and several are deliberately
confusable, which is how this goes wrong in practice: not the agent failing, but the agent
choosing confidently and being believed. [docs/populating.md](docs/populating.md) covers what
goes into a catalog and in what order.

## Try it in your own project

You need a Google Cloud project with billing (policy tags need it), `gcloud` signed in, and
Python 3.11 or later.

```bash
pip install -r requirements.txt
cp config/catalog.example.json config/catalog.json   # set project, region, datasets
gcloud auth application-default login

# 1. Sample tables for a made-up events company, plus a policy tag on two contact columns
python -m sample_data.load --config config/catalog.json --reader group:crm-team@example.com

# 2. Business-context aspect type, attached to one table
PROJECT=your-gcp-project REGION=eu ./knowledge_catalog/setup.sh

# 3. Build the catalog
python -m catalog.build --config config/catalog.json
```

Then in BigQuery:

```sql
SELECT full_name, owner, certified, gaps FROM meta.catalog ORDER BY full_name;
SELECT * FROM meta.catalog_gaps;
```

The sample leaves some gaps on purpose: `vendor_payments` has no owner and an undocumented
column, and the `v_monthly_margin` view has no description.

## The MCP server

```bash
CATALOG_CONFIG=config/catalog.json CATALOG_CALLER=analytics-agent@your-gcp-project.iam.gserviceaccount.com \
  python -m mcp_server.server
```

Five tools. The caller's groups come from `llm_callers` in the config.

| Tool | For |
|---|---|
| `search_catalog(query)` | Find tables for a question |
| `describe_table(table)` | One table's owner, grain, columns and verified queries |
| `find_column(query)` | When you know the field but not the table |
| `list_gaps(owner)` | What is undocumented or unowned, for a steward rather than an analyst |
| `explain_access(table)` | Which grant lets you read it, and what is withheld |

Every one of them is filtered by the caller, and the filtering is the point rather than a
feature. Tables the caller can't read never appear, in any tool. Columns behind a policy tag
the caller doesn't hold are left out of `describe_table`, are not searchable through
`find_column`, don't raise a table's rank in `search_catalog`, and are reported by
`explain_access` only as a count and the tags involved, never by name. A verified query whose
SQL names such a column is dropped whole.

`explain_access` deliberately cannot answer "why can I not read table X". Answering that would
confirm X exists, which would make it a way to enumerate what is being hidden. For a table the
caller can't see it gives the same answer as `describe_table`: no such table that you can read.

To try it without Google Cloud, point `CATALOG_FILE` at `sample_data/catalog_export.json`.

Add it to Claude Desktop or Claude Code as a stdio server with the same command and variables.

## Permissions for the build

Start here, and read the paragraph after the list before you grant anything, because the first
line is broader than it looks and this list used to be wrong.

- `roles/bigquery.admin` on the project, or a role that carries `bigquery.tables.list` and
  `bigquery.tables.get` across **every** dataset in the region
- `roles/datacatalog.viewer` (policy tag names and readers)
- `roles/dataplex.catalogViewer` (business-context aspects)
- `roles/bigquery.dataEditor` on the catalog dataset and `roles/bigquery.jobUser` on the project

The first line is the awkward one. `02_tables.sql` and `03_columns.sql` read the region-wide
views, `region-<region>.INFORMATION_SCHEMA.TABLE_OPTIONS` and `COLUMN_FIELD_PATHS`, which are
evaluated across every dataset in the project at once rather than per dataset. Running the build
as a project **Owner** is not enough: it fails with

```
Access Denied: Table <project>:region-us.INFORMATION_SCHEMA.COLUMN_FIELD_PATHS:
User does not have the required permissions ('bigquery.tables.list' permission(s) at the
dataset level; and 'bigquery.tables.get' permission(s) at the table level)
```

and starts working once `roles/bigquery.admin` is granted explicitly. That is observed on a
clean project, not inferred. An earlier version of this list named only
`roles/bigquery.metadataViewer` on the final datasets, which does not work.

Asking a client's security team for project-wide BigQuery Admin in order to build a catalog is
a worse conversation than it needs to be. Reading each dataset's own
`<dataset>.INFORMATION_SCHEMA` views instead, looping over the datasets already named in the
config, would need only read on the datasets the catalog was pointed at. That change has not
been made here.

## Running it on a schedule

The SQL files (`sql/02` to `sql/04`) can run as BigQuery scheduled queries. The two collectors
need Python, so the simplest setup is the whole `catalog.build` as a Cloud Run job triggered daily
by Cloud Scheduler.

## Limits

- The build reads the region-wide `INFORMATION_SCHEMA`, so it needs BigQuery permissions across the whole project rather than only the datasets it catalogs. Per-dataset views would fix this; see the permissions section.
- Project-level and folder-level roles are not expanded per table; use the IAM policy analyzer for those.
- Search is plain word overlap, fine for a few hundred tables. Larger catalogs want vector search.
- Row-level access policies and data masking rules are not collected yet.

See [docs/comparison.md](docs/comparison.md) for when to use a hand-kept registry, this generated
catalog, Knowledge Catalog or a semantic layer.

## Tests

```bash
pytest -q
```

The tests cover the access rules, the column filtering for agents, the business-context checks,
and that every SQL file renders and parses as BigQuery SQL. They don't call Google Cloud.
