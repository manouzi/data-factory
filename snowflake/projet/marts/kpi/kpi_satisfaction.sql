-- Satisfaction moyenne des clients actifs (score 0-1 calculé par le CRM en fin de période).
-- Le CRM ne publie qu'un instantané : le KPI n'existe que le jour du calcul.
SELECT
  'satisfaction' AS kpi_id,
  CAST(s.computed_at AS DATE) AS date_day,
  SUM(s.score) AS numerator,
  CAST(COUNT(*) AS DOUBLE) AS denominator,
  AVG(s.score) AS value
FROM {{ ref('stg_crm__satisfaction') }} AS s
JOIN {{ ref('dim_customer') }} AS c
  ON c.customer_id = s.customer_id AND c.is_current AND c.status = 'actif'
GROUP BY
  2
