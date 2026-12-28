-- Creates the dataset that holds the catalog. Safe to run more than once.
-- Every table here is CREATE OR REPLACE, like 02 to 04. These two were once
-- CREATE TABLE IF NOT EXISTS, which quietly made this file authoritative only
-- on the very first build: afterwards the table kept whatever schema it had
-- acquired, and a schema damaged once stayed damaged on every later run. That
-- contradicted the point of the design, which is that the catalog is rebuilt
-- from scratch and so cannot drift away from the warehouse. Both tables are
-- truncated and reloaded on every build, so there is no data to preserve.
CREATE SCHEMA IF NOT EXISTS `${project}.${catalog}`
OPTIONS (
  location = '${region}',
  description = 'Generated metadata catalog of final tables and views. Rebuilt on a schedule. Do not edit by hand.'
);

-- Access rows collected from BigQuery IAM, dataset access lists and policy tags (see catalog/collect_access.py).
CREATE OR REPLACE TABLE `${project}.${catalog}.catalog_access` (
  dataset_id STRING NOT NULL OPTIONS (description = 'Dataset the grant applies to.'),
  table_name STRING OPTIONS (description = 'Table or view the grant applies to. NULL for a dataset-level grant.'),
  column_name STRING OPTIONS (description = 'Column the grant applies to, through a policy tag. NULL otherwise.'),
  level STRING NOT NULL OPTIONS (description = 'dataset, table or policy_tag.'),
  principal STRING NOT NULL OPTIONS (description = 'Who has access, for example group:analysts@example.com.'),
  role STRING NOT NULL OPTIONS (description = 'Role or access level, for example roles/bigquery.dataViewer or READER.'),
  policy_tag STRING OPTIONS (description = 'Display name of the policy tag, for column-level grants.'),
  collected_at TIMESTAMP NOT NULL
)
OPTIONS (description = 'Who can read each final dataset, table and tagged column. Rebuilt by the access collector.');

-- Business context read from Knowledge Catalog aspects (see catalog/collect_aspects.py).
CREATE OR REPLACE TABLE `${project}.${catalog}.catalog_usage` (
  dataset_id STRING OPTIONS (description = 'Dataset the table is in.'),
  table_name STRING OPTIONS (description = 'Table name.'),
  queries INT64 OPTIONS (description = 'Successful queries touching this table in the window.'),
  distinct_callers INT64 OPTIONS (description = 'How many different people queried it in the window.'),
  last_queried_at TIMESTAMP OPTIONS (description = 'Most recent successful query touching it.'),
  collected_at STRING OPTIONS (description = 'When this row was collected.')
)
OPTIONS (description = 'Query history per final table, from INFORMATION_SCHEMA.JOBS. Generated, do not edit.');

CREATE OR REPLACE TABLE `${project}.${catalog}.catalog_business_context` (
  dataset_id STRING NOT NULL,
  table_name STRING NOT NULL,
  owner STRING,
  domain STRING,
  grain STRING OPTIONS (description = 'What one row represents, for example one booking.'),
  refresh_cadence STRING,
  certified BOOL OPTIONS (description = 'True when the owner has signed off the table for reporting and AI use.'),
  llm_notes STRING OPTIONS (description = 'Short guidance for AI agents, for example which date column to filter on.'),
  superseded_by STRING OPTIONS (description = 'Full name of the table that replaced this one. Null when the table is current.'),
  preferred_date_column STRING OPTIONS (description = 'The date column to filter on when the table has several and the question does not say which.'),
  join_hints STRING OPTIONS (description = 'How this table joins to others, so an agent does not guess a join and silently duplicate rows.'),
  not_for STRING OPTIONS (description = 'Questions this table cannot answer, so an agent can rule it out rather than guess.'),
  collected_at TIMESTAMP NOT NULL
)
OPTIONS (description = 'Business context from the business-context aspect in Knowledge Catalog.');
