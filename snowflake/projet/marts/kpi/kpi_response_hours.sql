-- Délai de première réponse SAV (heures), pour les tickets ayant reçu leur réponse ce jour.
SELECT
  'response_hours' AS kpi_id,
  d.date_day,
  SUM(t.response_hours) AS numerator,
  CAST(COUNT(t.ticket_id) AS DOUBLE) AS denominator,
  AVG(t.response_hours) AS value
FROM {{ ref('dim_date') }} AS d
LEFT JOIN {{ ref('fact_ticket') }} AS t
  ON t.answered_date = d.date_day
GROUP BY
  d.date_day
