-- Taux de service : part des premières tentatives d'affectation servies immédiatement sur stock.
-- Numérateur : commandes affectées du premier coup, datées de leur affectation (order.allocated).
-- Dénominateur : ces mêmes commandes + les commandes mises en attente à leur première tentative, datées de
-- leur mise en attente (order.backordered). Succès et échec sont datés par l'événement de la même tentative :
-- le taux d'un jour est toujours <= 1 (définition du moteur 1.3.0). Les déblocages ultérieurs ne comptent pas.
WITH first_ok AS (
  SELECT
    CAST(allocated_at AS DATE) AS date_day,
    COUNT(*) AS n
  FROM {{ ref('fact_order') }}
  WHERE
    is_first_time_allocated
  GROUP BY
    1
), first_ko AS (
  SELECT
    CAST(backordered_at AS DATE) AS date_day,
    COUNT(*) AS n
  FROM {{ ref('fact_order') }}
  WHERE
    NOT backordered_at IS NULL
  GROUP BY
    1
)
SELECT
  'fill_rate' AS kpi_id,
  d.date_day,
  CAST(COALESCE(a.n, 0) AS DOUBLE) AS numerator,
  CAST((
    COALESCE(a.n, 0) + COALESCE(b.n, 0)
  ) AS DOUBLE) AS denominator,
  CAST(COALESCE(a.n, 0) AS DOUBLE) / NULLIF(COALESCE(a.n, 0) + COALESCE(b.n, 0), 0) AS value
FROM {{ ref('dim_date') }} AS d
LEFT JOIN first_ok AS a
  USING (date_day)
LEFT JOIN first_ko AS b
  USING (date_day)
