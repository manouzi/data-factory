-- Réalisé du mois comparé aux objectifs saisis par le contrôle de gestion (classeur Excel).
-- Le réalisé d'un mois incomplet est aussi projeté au prorata des jours écoulés.
WITH days AS (
  SELECT
    month_start,
    COUNT(*) AS days_elapsed
  FROM {{ ref('dim_date') }}
  GROUP BY
    1
), actual AS (
  SELECT
    d.month_start,
    SUM(IFF(k.kpi_id = 'revenue', k.value, NULL)) AS revenue,
    SUM(IFF(k.kpi_id = 'orders', k.value, NULL)) AS orders,
    CAST(SUM(IFF(k.kpi_id = 'otd_rate', k.numerator, NULL)) AS DOUBLE) / NULLIF(SUM(IFF(k.kpi_id = 'otd_rate', k.denominator, NULL)), 0) AS otd_rate,
    CAST(SUM(IFF(k.kpi_id = 'op_margin', k.numerator, NULL)) AS DOUBLE) / NULLIF(SUM(IFF(k.kpi_id = 'op_margin', k.denominator, NULL)), 0) AS op_margin
  FROM {{ ref('mart_kpi_daily') }} AS k
  JOIN {{ ref('dim_date') }} AS d
    USING (date_day)
  GROUP BY
    1
)
SELECT
  t.month_start,
  dd.days_elapsed,
  DAY(LAST_DAY(t.month_start)) AS days_in_month,
  a.revenue,
  t.revenue_target,
  CAST(a.revenue AS DOUBLE) / dd.days_elapsed * DAY(LAST_DAY(t.month_start)) AS revenue_projected,
  a.orders,
  t.orders_target,
  a.otd_rate,
  t.otd_target,
  a.op_margin,
  t.op_margin_target
FROM {{ ref('stg_fin__targets') }} AS t
LEFT JOIN actual AS a
  USING (month_start)
LEFT JOIN days AS dd
  USING (month_start)
