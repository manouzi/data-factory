-- Cohérence entre systèmes : l'heure d'expédition de l'OMS et l'heure d'enlèvement du transporteur
-- doivent coïncider (à quelques minutes près). Un écart systématique signale un problème de fuseau horaire.
-- severity: error
-- owner: DSI
select tracking_no, order_id, oms_shipped_at, picked_up_at,
       datediff('minute', picked_up_at, oms_shipped_at) as ecart_minutes
from {{ ref('fact_shipment') }}
where picked_up_at is not null and oms_shipped_at is not null
  and abs(datediff('minute', picked_up_at, oms_shipped_at)) > 5
