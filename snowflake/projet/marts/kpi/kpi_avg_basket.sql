-- Panier moyen : valeur commandée / commandes créées (vue « prise de commande », pas « facturation »).
SELECT
  'avg_basket' AS kpi_id,
  d.date_day,
  SUM(f.order_value) AS numerator,
  CAST(COUNT(f.order_id) AS DOUBLE) AS denominator,
  CAST(SUM(f.order_value) AS DOUBLE) / NULLIF(COUNT(f.order_id), 0) AS value
FROM {{ ref('dim_date') }} AS d
LEFT JOIN {{ ref('fact_order') }} AS f
  ON f.created_date = d.date_day
GROUP BY
  d.date_day
