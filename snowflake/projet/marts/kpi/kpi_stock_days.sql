-- Couverture de stock en jours : valeur du stock en fin de journée / coût des ventes moyen
-- (moyenne glissante du jour et des 7 jours précédents, comme la convention de gestion d'Ostral).
WITH stock AS (
  SELECT
    date_day,
    SUM(stock_value) AS stock_value
  FROM {{ ref('fact_stock_daily') }}
  GROUP BY
    date_day
), cogs AS (
  SELECT
    d.date_day,
    COALESCE(SUM(f.cost_amount), 0) AS cogs
  FROM {{ ref('dim_date') }} AS d
  LEFT JOIN {{ ref('fact_order_line') }} AS f
    ON f.shipped_date = d.date_day
  GROUP BY
    d.date_day
), w AS (
  SELECT
    c.date_day,
    s.stock_value,
    AVG(c.cogs) OVER (ORDER BY c.date_day rows BETWEEN 7 preceding AND CURRENT ROW) AS avg_cogs
  FROM cogs AS c
  JOIN stock AS s
    USING (date_day)
)
SELECT
  'stock_days' AS kpi_id,
  date_day,
  stock_value AS numerator,
  avg_cogs AS denominator,
  ROUND(CAST(stock_value AS DOUBLE) / NULLIF(avg_cogs, 0), 1) AS value
FROM w
