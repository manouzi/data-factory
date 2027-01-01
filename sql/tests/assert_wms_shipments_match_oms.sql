-- Cohérence entre systèmes : les sorties de stock du WMS (SHIP) d'une commande égalent ses quantités commandées.
-- Un écart signale une double saisie, un mouvement perdu ou une commande modifiée après expédition.
-- severity: error
-- owner: LOG
with wms as (
    select ref as order_id, -sum(qty) as shipped_units
    from {{ ref('stg_wms__stock_movements') }} where reason_code = 'SHIP' group by 1
),
oms as (
    select order_id, units from {{ ref('fact_order') }} where shipped_at is not null
)
select coalesce(wms.order_id, oms.order_id) as order_id, oms.units, wms.shipped_units
from wms full join oms using (order_id)
where coalesce(oms.units, -1) <> coalesce(wms.shipped_units, -1)
