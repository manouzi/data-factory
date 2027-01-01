-- Complétude : chaque commande créée selon le flux d'événements existe dans l'OMS répliqué, et inversement.
-- severity: error
-- owner: DATA
with ev as (select distinct entity_id as order_id from {{ ref('stg_app__events') }} where event_type = 'order.created')
select coalesce(ev.order_id, o.order_id) as order_id, ev.order_id is not null as dans_evenements, o.order_id is not null as dans_oms
from ev full join {{ ref('fact_order') }} o using (order_id)
where ev.order_id is null or o.order_id is null
