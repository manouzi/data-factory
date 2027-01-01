-- Cohérence entre systèmes : l'heure d'expédition de l'OMS et l'heure d'enlèvement du transporteur
-- doivent coïncider (à quelques minutes près). Un écart systématique signale un problème de fuseau horaire.
-- severity: error
-- owner: DSI
SELECT
  tracking_no,
  order_id,
  oms_shipped_at,
  picked_up_at,
  DATEDIFF(MINUTE, picked_up_at, oms_shipped_at) AS ecart_minutes
FROM {{ ref('fact_shipment') }}
WHERE
  NOT picked_up_at IS NULL
  AND NOT oms_shipped_at IS NULL
  AND ABS(DATEDIFF(MINUTE, picked_up_at, oms_shipped_at)) > 5
