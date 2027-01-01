-- Ponctualité (OTD) : part des commandes livrées ce jour au plus tard à la date promise.
SELECT
  'otd_rate' AS kpi_id,
  d.date_day,
  CAST(COUNT_IF(f.is_on_time) AS DOUBLE) AS numerator,
  CAST(COUNT(f.order_id) AS DOUBLE) AS denominator,
  CAST(COUNT_IF(f.is_on_time) AS DOUBLE) / NULLIF(COUNT(f.order_id), 0) AS value
FROM {{ ref('dim_date') }} AS d
LEFT JOIN {{ ref('fact_order') }} AS f
  ON f.delivered_date = d.date_day
GROUP BY
  d.date_day
