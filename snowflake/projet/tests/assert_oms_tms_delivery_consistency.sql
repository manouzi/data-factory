-- Cohérence entre systèmes : une commande livrée selon l'OMS doit avoir un scan DELIVERED chez le transporteur.
-- Les scans du dernier jour arrivant le lendemain (après la fin du run) expliquent un petit reliquat.
-- severity: warn
-- owner: LOG
SELECT
  o.order_id,
  o.delivered_at,
  s.delivered_at AS tms_delivered_at
FROM {{ ref('fact_order') }} AS o
LEFT JOIN {{ ref('fact_shipment') }} AS s
  USING (order_id)
WHERE
  NOT o.delivered_at IS NULL AND s.delivered_at IS NULL
