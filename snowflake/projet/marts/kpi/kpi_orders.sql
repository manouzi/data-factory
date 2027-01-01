-- Commandes créées dans la journée (y compris celles rejetées ensuite au paiement).
SELECT
  'orders' AS kpi_id,
  d.date_day,
  CAST(COUNT(f.order_id) AS DOUBLE) AS numerator,
  CAST(NULL AS DOUBLE) AS denominator,
  CAST(COUNT(f.order_id) AS DOUBLE) AS value
FROM {{ ref('dim_date') }} AS d
LEFT JOIN {{ ref('fact_order') }} AS f
  ON f.created_date = d.date_day
GROUP BY
  d.date_day
