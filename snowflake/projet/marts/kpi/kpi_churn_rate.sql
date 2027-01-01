-- Attrition quotidienne : clients perdus dans la journée / clients actifs au début de la journée.
SELECT
  'churn_rate' AS kpi_id,
  date_day,
  CAST(churned AS DOUBLE) AS numerator,
  CAST(active_start AS DOUBLE) AS denominator,
  CAST(churned AS DOUBLE) / NULLIF(active_start, 0) AS value
FROM {{ ref('fact_customer_daily') }}
