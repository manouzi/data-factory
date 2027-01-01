-- Taux de réclamation : tickets ouverts ce jour / commandes livrées ce jour (rapport de deux flux du même jour).
-- Définition de la direction (et du moteur 1.2.0). Elle est lisible au quotidien mais mélange des cohortes :
-- un ticket ouvert aujourd'hui porte souvent sur une livraison d'hier. La vue par cohorte de livraison
-- reste disponible dans core.fact_ticket (order_delivered_date).
WITH deliv AS (
  SELECT
    delivered_date AS date_day,
    COUNT(*) AS delivered
  FROM {{ ref('fact_order') }}
  WHERE
    NOT delivered_date IS NULL
  GROUP BY
    1
), tk AS (
  SELECT
    created_date AS date_day,
    COUNT(*) AS tickets
  FROM {{ ref('fact_ticket') }}
  GROUP BY
    1
)
SELECT
  'claim_rate' AS kpi_id,
  d.date_day,
  CAST(COALESCE(tk.tickets, 0) AS DOUBLE) AS numerator,
  CAST(COALESCE(deliv.delivered, 0) AS DOUBLE) AS denominator,
  CAST(COALESCE(tk.tickets, 0) AS DOUBLE) / NULLIF(deliv.delivered, 0) AS value
FROM {{ ref('dim_date') }} AS d
LEFT JOIN deliv
  USING (date_day)
LEFT JOIN tk
  USING (date_day)
