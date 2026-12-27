-- One row per final table and view, with its description and labels, read straight from BigQuery.
-- Descriptions stay on the objects themselves (where Gemini in BigQuery and other tools also read them);
-- this table only collects them in one place.
CREATE OR REPLACE TABLE `${project}.${catalog}.catalog_tables`
OPTIONS (description = 'Final tables and views with descriptions and labels. Generated from INFORMATION_SCHEMA.')
AS
WITH options AS (
  SELECT
    table_schema,
    table_name,
    -- option_value for a description is a JSON string literal, quotes and escapes included,
    -- so JSON_VALUE is what unwraps it. BigQuery rejects the SAFE. prefix on JSON functions
    -- ("SAFE with function json_value is not supported"), so the shape is checked first
    -- rather than the error being caught after the fact.
    MAX(IF(option_name = 'description',
           IF(STARTS_WITH(option_value, '"'), JSON_VALUE(option_value), option_value), NULL)) AS description,
    MAX(IF(option_name = 'labels', option_value, NULL)) AS labels_raw
  FROM `${project}.region-${region}.INFORMATION_SCHEMA.TABLE_OPTIONS`
  GROUP BY table_schema, table_name
),
views AS (
  SELECT table_schema, table_name, view_definition
  FROM `${project}.region-${region}.INFORMATION_SCHEMA.VIEWS`
)
SELECT
  t.table_catalog AS project_id,
  t.table_schema AS dataset_id,
  t.table_name,
  t.table_type,
  t.creation_time,
  NULLIF(TRIM(o.description), '') AS description,
  REGEXP_EXTRACT_ALL(o.labels_raw, r'STRUCT\("([^"]+)"') AS label_keys,
  REGEXP_EXTRACT(o.labels_raw, r'STRUCT\("owner", "([^"]*)"\)') AS owner_label,
  LEFT(v.view_definition, 4000) AS view_definition,
  CURRENT_TIMESTAMP() AS indexed_at
FROM `${project}.region-${region}.INFORMATION_SCHEMA.TABLES` AS t
LEFT JOIN options AS o USING (table_schema, table_name)
LEFT JOIN views AS v USING (table_schema, table_name)
WHERE t.table_schema IN UNNEST(${final_datasets})
  AND t.table_type IN ('BASE TABLE', 'VIEW', 'MATERIALIZED VIEW');
