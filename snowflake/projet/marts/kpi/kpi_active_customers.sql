-- Clients actifs en fin de journée (fiches CRM non perdues).
SELECT
  'active_customers' AS kpi_id,
  date_day,
  CAST(active_customers AS DOUBLE) AS numerator,
  CAST(NULL AS DOUBLE) AS denominator,
  CAST(active_customers AS DOUBLE) AS value
FROM {{ ref('fact_customer_daily') }}
