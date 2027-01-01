-- Ponctualité fournisseurs : commandes d'achat arrivées à l'heure prévue / arrivées ce jour.
SELECT
  'supplier_otd' AS kpi_id,
  d.date_day,
  CAST(COUNT_IF(p.is_on_time) AS DOUBLE) AS numerator,
  CAST(COUNT(p.po_id) AS DOUBLE) AS denominator,
  CAST(COUNT_IF(p.is_on_time) AS DOUBLE) / NULLIF(COUNT(p.po_id), 0) AS value
FROM {{ ref('dim_date') }} AS d
LEFT JOIN {{ ref('fact_purchase_order') }} AS p
  ON p.arrived_date = d.date_day
GROUP BY
  d.date_day
