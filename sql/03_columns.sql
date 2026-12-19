-- One row per column (nested fields included), with its description and the policy tags on it.
CREATE OR REPLACE TABLE `${project}.${catalog}.catalog_columns`
OPTIONS (description = 'Columns of final tables and views with descriptions and policy tags. Generated from INFORMATION_SCHEMA.')
AS
SELECT
  c.table_schema AS dataset_id,
  c.table_name,
  c.column_name,
  c.field_path,
  c.data_type,
  NULLIF(TRIM(c.description), '') AS description,
  c.policy_tags,
  CURRENT_TIMESTAMP() AS indexed_at
FROM `${project}.region-${region}.INFORMATION_SCHEMA.COLUMN_FIELD_PATHS` AS c
WHERE c.table_schema IN UNNEST(${final_datasets});
