-- Marge opérationnelle = résultat opérationnel / chiffre d'affaires.
-- Résultat = CA − coût des ventes − transport − commissions − avoirs − coût de possession du stock (taux annuel de la finance, var holding_rate)
--            − charges analytiques de l'ERP (paie, intérim, service client, marketing, structure).
WITH ol AS (
  SELECT
    shipped_date AS date_day,
    SUM(amount) AS revenue,
    SUM(cost_amount) AS cogs,
    SUM(commission_amount) AS commission
  FROM {{ ref('fact_order_line') }}
  WHERE
    NOT shipped_date IS NULL
  GROUP BY
    1
), tr AS (
  SELECT
    pickup_date AS date_day,
    SUM(billed_amount) AS shipping
  FROM {{ ref('fact_shipment') }}
  GROUP BY
    1
), rf AS (
  SELECT
    refund_date AS date_day,
    SUM(amount) AS refunds
  FROM {{ ref('fact_refund') }}
  GROUP BY
    1
), st AS (
  SELECT
    date_day,
    CAST(SUM(stock_value) * {{ var('holding_rate') }} AS DOUBLE) / 365 AS holding
  FROM {{ ref('fact_stock_daily') }}
  GROUP BY
    1
), gl AS (
  SELECT
    date_day,
    SUM(amount) AS overheads
  FROM {{ ref('fact_cost_daily') }}
  GROUP BY
    1
), pnl AS (
  SELECT
    d.date_day,
    COALESCE(ol.revenue, 0) AS revenue,
    COALESCE(ol.revenue, 0) - COALESCE(ol.cogs, 0) - COALESCE(tr.shipping, 0) - COALESCE(ol.commission, 0) - COALESCE(rf.refunds, 0) - COALESCE(st.holding, 0) - COALESCE(gl.overheads, 0) AS op_profit
  FROM {{ ref('dim_date') }} AS d
  LEFT JOIN ol
    USING (date_day)
  LEFT JOIN tr
    USING (date_day)
  LEFT JOIN rf
    USING (date_day)
  LEFT JOIN st
    USING (date_day)
  LEFT JOIN gl
    USING (date_day)
)
SELECT
  'op_margin' AS kpi_id,
  date_day,
  op_profit AS numerator,
  revenue AS denominator,
  CAST(op_profit AS DOUBLE) / NULLIF(revenue, 0) AS value
FROM pnl
