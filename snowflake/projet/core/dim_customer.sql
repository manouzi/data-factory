-- Dimension client historisée (SCD2) à partir des versions observées dans le CRM.
-- Attributs suivis : segment, zone, canal préféré, palier de valeur, statut.
WITH v AS (
  SELECT
    *,
    MD5(
      CONCAT_WS(
        '|',
        COALESCE(CAST(segment_id AS VARCHAR), ''),
        COALESCE(CAST(zone_id AS VARCHAR), ''),
        COALESCE(CAST(channel_id AS VARCHAR), ''),
        COALESCE(CAST(value_tier AS VARCHAR), ''),
        COALESCE(CAST(status AS VARCHAR), '')
      )
    ) AS attr_hash
  FROM {{ ref('stg_crm__customers') }}
), flagged AS (
  SELECT
    *,
    CASE
      WHEN LAG(attr_hash) OVER (PARTITION BY customer_id ORDER BY updated_at) IS DISTINCT FROM attr_hash
      THEN 1
      ELSE 0
    END AS is_change
  FROM v
), islands AS (
  SELECT
    *,
    SUM(is_change) OVER (PARTITION BY customer_id ORDER BY updated_at) AS version_no
  FROM flagged
), versions AS (
  SELECT
    customer_id,
    version_no,
    MIN(updated_at) AS valid_from_ts,
    MIN_BY(segment_id, updated_at) AS segment_id,
    MIN_BY(zone_id, updated_at) AS zone_id,
    MIN_BY(channel_id, updated_at) AS channel_id,
    MIN_BY(value_tier, updated_at) AS value_tier,
    MIN_BY(status, updated_at) AS status,
    MAX(created_at) AS created_at,
    MAX(churned_at) AS churned_at,
    MAX(churn_reason) AS churn_reason
  FROM islands
  GROUP BY
    customer_id,
    version_no
)
SELECT
  customer_id || '#' || version_no AS customer_sk,
  customer_id,
  version_no,
  segment_id,
  zone_id,
  channel_id,
  value_tier,
  status,
  created_at,
  MAX(churned_at) OVER (PARTITION BY customer_id) AS churned_at,
  MAX(churn_reason) OVER (PARTITION BY customer_id) AS churn_reason,
  valid_from_ts AS valid_from,
  COALESCE(
    LEAD(valid_from_ts) OVER (PARTITION BY customer_id ORDER BY version_no),
    CAST('9999-12-31' AS TIMESTAMPNTZ)
  ) AS valid_to,
  LEAD(valid_from_ts) OVER (PARTITION BY customer_id ORDER BY version_no) IS NULL AS is_current
FROM versions
