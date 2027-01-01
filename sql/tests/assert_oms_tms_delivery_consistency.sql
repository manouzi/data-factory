-- Cohérence entre systèmes : une commande livrée selon l'OMS doit avoir un scan DELIVERED chez le transporteur.
-- Les scans du dernier jour arrivant le lendemain (après la fin du run) expliquent un petit reliquat.
-- severity: warn
-- owner: LOG
select o.order_id, o.delivered_at, s.delivered_at as tms_delivered_at
from {{ ref('fact_order') }} o
left join {{ ref('fact_shipment') }} s using (order_id)
where o.delivered_at is not null and s.delivered_at is null
