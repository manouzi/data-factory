-- Fait « colis » vu par le transporteur (TMS), rapproché de la commande (OMS).
with s as (
    select
        tracking_no,
        any_value(order_id)                                    as order_id,
        any_value(warehouse_id)                                as warehouse_id,
        min(event_at) filter (where event = 'PICKUP')          as picked_up_at,
        max(event_at) filter (where event = 'DELIVERED')       as delivered_at,
        count(*) filter (where event = 'FAILED')               as failed_attempts,
        max(weight_kg)                                         as weight_kg,
        sum(parcels) filter (where event = 'PICKUP')          as parcels,
        sum(billed_amount) filter (where event = 'PICKUP')     as billed_amount
    from {{ ref('stg_tms__tracking_events') }}
    group by tracking_no
)
select
    s.tracking_no,
    s.order_id,
    s.warehouse_id,
    s.picked_up_at,
    cast(s.picked_up_at as date)       as pickup_date,
    s.delivered_at,
    cast(s.delivered_at as date)       as delivered_date,
    s.failed_attempts,
    s.weight_kg,
    s.parcels,
    s.billed_amount,
    o.shipped_at                        as oms_shipped_at,
    o.delivered_at                      as oms_delivered_at,
    o.promised_date
from s
left join {{ ref('fact_order') }} o using (order_id)
