-- Ruptures : couples (entrepôt, article) sans stock disponible alors que des commandes l'attendent.
SELECT
  'stockout_skus' AS kpi_id,
  date_day,
  CAST(COUNT_IF(is_stockout) AS DOUBLE) AS numerator,
  CAST(COUNT(*) AS DOUBLE) AS denominator,
  CAST(COUNT_IF(is_stockout) AS DOUBLE) AS value
FROM {{ ref('fact_stock_daily') }}
GROUP BY
  date_day
