-- The single catalog: one row per final table or view, with its columns, who can read it,
-- its business context and anything missing. This is the table people browse and AI agents read.
CREATE OR REPLACE TABLE `${project}.${catalog}.catalog`
OPTIONS (description = 'One row per final table or view: descriptions, columns, access and gaps. Generated, do not edit.')
AS
WITH cols AS (
  SELECT
    dataset_id,
    table_name,
    ARRAY_AGG(STRUCT(field_path AS name, data_type, description, policy_tags) ORDER BY field_path) AS columns,
    COUNTIF(description IS NULL) AS columns_missing_description,
    COUNT(*) AS column_count
  FROM `${project}.${catalog}.catalog_columns`
  GROUP BY dataset_id, table_name
),
dataset_access AS (
  SELECT dataset_id, ARRAY_AGG(STRUCT(level, principal, role, CAST(NULL AS STRING) AS column_name, policy_tag)) AS grants
  FROM `${project}.${catalog}.catalog_access`
  WHERE level = 'dataset'
  GROUP BY dataset_id
),
table_access AS (
  SELECT dataset_id, table_name,
         ARRAY_AGG(STRUCT(level, principal, role, column_name, policy_tag)) AS grants
  FROM `${project}.${catalog}.catalog_access`
  WHERE level IN ('table', 'policy_tag')
  GROUP BY dataset_id, table_name
)
SELECT
  t.project_id,
  t.dataset_id,
  t.table_name,
  CONCAT(t.project_id, '.', t.dataset_id, '.', t.table_name) AS full_name,
  t.table_type,
  t.description,
  COALESCE(b.owner, t.owner_label) AS owner,
  b.domain,
  b.grain,
  b.refresh_cadence,
  COALESCE(b.certified, FALSE) AS certified,
  b.llm_notes,
  b.superseded_by,
  b.preferred_date_column,
  b.join_hints,
  b.not_for,
  COALESCE(u.queries, 0) AS queries_30d,
  COALESCE(u.distinct_callers, 0) AS distinct_callers_30d,
  u.last_queried_at,
  t.view_definition,
  c.columns,
  ARRAY_CONCAT(IFNULL(da.grants, ARRAY<STRUCT<level STRING, principal STRING, role STRING, column_name STRING, policy_tag STRING>>[]), IFNULL(ta.grants, ARRAY<STRUCT<level STRING, principal STRING, role STRING, column_name STRING, policy_tag STRING>>[])) AS access,
  ARRAY(
    -- A superseded table reports one gap and no others. Asking a team to
    -- describe the columns of a table they have already replaced puts work in
    -- the queue that nobody should do, and a queue with work in it that should
    -- not be done is a queue people stop trusting. The correct action here is
    -- to drop the table, which is one item, not four.
    SELECT gap FROM UNNEST(IF(b.superseded_by IS NOT NULL,
      [FORMAT('superseded by %s; drop it', b.superseded_by)],
      [
      IF(t.description IS NULL, 'table has no description', NULL),
      IF(c.columns_missing_description > 0,
         FORMAT('%d of %d columns have no description', c.columns_missing_description, c.column_count), NULL),
      IF(COALESCE(b.owner, t.owner_label) IS NULL, 'no owner', NULL),
      IF(b.grain IS NULL, 'no grain', NULL),
      IF(da.grants IS NULL AND ta.grants IS NULL, 'no explicit access grants found', NULL)
    ])) AS gap
    WHERE gap IS NOT NULL
  ) AS gaps,
  t.indexed_at
FROM `${project}.${catalog}.catalog_tables` AS t
LEFT JOIN cols AS c USING (dataset_id, table_name)
LEFT JOIN dataset_access AS da USING (dataset_id)
LEFT JOIN table_access AS ta USING (dataset_id, table_name)
LEFT JOIN `${project}.${catalog}.catalog_business_context` AS b USING (dataset_id, table_name)
LEFT JOIN `${project}.${catalog}.catalog_usage` AS u USING (dataset_id, table_name);

-- What still needs attention, for a weekly owner report or a dashboard tile.
CREATE OR REPLACE VIEW `${project}.${catalog}.catalog_gaps`
OPTIONS (description = 'Final tables and views with missing descriptions, owners or access grants.')
AS
SELECT full_name, owner, gap, queries_30d, distinct_callers_30d, last_queried_at
FROM `${project}.${catalog}.catalog`, UNNEST(gaps) AS gap
-- Busiest first. An alphabetical gaps list is the same as a random one, and a
-- random one is why documentation backlogs never get worked: the first item is
-- as likely to be a dead table as the one forty people query every morning.
ORDER BY queries_30d DESC, full_name;
