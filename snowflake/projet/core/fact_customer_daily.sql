-- Base clients en fin de journée : clients créés avant la fin du jour et non perdus à cette heure-là.
WITH d AS (
  SELECT
    date_day,
    date_day + INTERVAL '1 DAY' AS eod
  FROM {{ ref('dim_date') }}
), c AS (
  SELECT
    customer_id,
    created_at,
    churned_at
  FROM {{ ref('dim_customer') }}
  WHERE
    is_current
)
SELECT
  d.date_day,
  COUNT_IF(c.created_at < d.eod AND (
    c.churned_at IS NULL OR c.churned_at >= d.eod
  )) AS active_customers,
  COUNT_IF(c.churned_at >= d.date_day AND c.churned_at < d.eod) AS churned,
  COUNT_IF(c.created_at >= d.date_day AND c.created_at < d.eod) AS acquired,
  COUNT_IF(
    c.created_at < d.date_day
    AND (
      c.churned_at IS NULL OR c.churned_at >= d.date_day
    )
  ) AS active_start
FROM d
CROSS JOIN c
GROUP BY
  d.date_day
