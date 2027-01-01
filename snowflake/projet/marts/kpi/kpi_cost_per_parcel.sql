-- Coût de transport par colis : (facturation colis par colis + capacité réservée hors contrat) / colis enlevés ce jour.
-- Une expédition lourde part en plusieurs colis (30 kg au plus par colis) : on divise par les colis, pas par les expéditions.
WITH tr AS (
  SELECT
    pickup_date AS date_day,
    SUM(billed_amount) AS billed,
    SUM(parcels) AS parcels
  FROM {{ ref('fact_shipment') }}
  WHERE
    NOT pickup_date IS NULL
  GROUP BY
    1
), cap AS (
  SELECT
    date_day,
    SUM(amount) AS reserved
  FROM {{ ref('fact_cost_daily') }}
  WHERE
    account = '624200'
  GROUP BY
    1
)
SELECT
  'cost_per_parcel' AS kpi_id,
  d.date_day,
  COALESCE(tr.billed, 0) + COALESCE(cap.reserved, 0) AS numerator,
  CAST(tr.parcels AS DOUBLE) AS denominator,
  CAST((
    COALESCE(tr.billed, 0) + COALESCE(cap.reserved, 0)
  ) AS DOUBLE) / NULLIF(tr.parcels, 0) AS value
FROM {{ ref('dim_date') }} AS d
LEFT JOIN tr
  USING (date_day)
LEFT JOIN cap
  USING (date_day)
