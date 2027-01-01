-- Tableau de bord par département : chaque KPI rattaché à son propriétaire, comparé à ses seuils.
SELECT
  c.owner AS dept,
  k.date_day,
  k.kpi_id,
  c.name AS kpi_name,
  c.unit,
  k.value,
  c.target,
  c.direction,
  CASE
    WHEN k.value IS NULL
    THEN 'sans donnée'
    WHEN c.direction = 'higher' AND k.value >= c.target
    THEN 'conforme'
    WHEN c.direction = 'higher' AND k.value >= c.alert
    THEN 'à surveiller'
    WHEN c.direction = 'lower' AND k.value <= c.target
    THEN 'conforme'
    WHEN c.direction = 'lower' AND k.value <= c.alert
    THEN 'à surveiller'
    WHEN c.target IS NULL
    THEN 'suivi'
    ELSE 'alerte'
  END AS status
FROM {{ ref('mart_kpi_daily') }} AS k
JOIN {{ ref('kpi_catalog') }} AS c
  ON c.kpi_id = k.kpi_id
