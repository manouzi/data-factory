-- Chiffre d'affaires reconnu à l'expédition (ƒ HT, après remise).
SELECT
  'revenue' AS kpi_id,
  d.date_day,
  COALESCE(SUM(f.amount), 0) AS numerator,
  CAST(NULL AS DOUBLE) AS denominator,
  COALESCE(SUM(f.amount), 0) AS value
FROM {{ ref('dim_date') }} AS d
LEFT JOIN {{ ref('fact_order_line') }} AS f
  ON f.shipped_date = d.date_day
GROUP BY
  d.date_day
