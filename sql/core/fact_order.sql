-- Fait « commande » : une ligne par commande, avec son cycle de vie complet.
with lines as (
    select order_id, count(*) as n_lines, sum(qty) as units, sum(qty * unit_price) as lines_value
    from {{ ref('stg_oms__order_lines') }} group by order_id
)
select
    o.order_id,
    o.customer_id,
    c.customer_sk,
    o.channel                                           as channel_id,
    o.zone                                              as zone_id,
    o.warehouse_id,
    o.campaign_id,
    o.status,
    o.created_at,
    cast(o.created_at as date)                          as created_date,
    o.validated_at, o.rejected_at, o.backordered_at, o.allocated_at, o.picked_at,
    o.shipped_at, o.delivered_at, o.cancelled_at,
    cast(o.shipped_at as date)                          as shipped_date,
    cast(o.delivered_at as date)                        as delivered_date,
    o.promised_date,
    o.order_value,
    o.discount_rate,
    l.n_lines,
    l.units,
    o.rejected_at is not null                           as is_rejected,
    -- servie du premier coup : validée et affectée sans passer par l'attente de stock
    (o.validated_at is not null and o.backordered_at is null and o.allocated_at is not null) as is_first_time_allocated,
    case when o.delivered_at is not null then cast(o.delivered_at as date) <= o.promised_date end as is_on_time,
    case when o.delivered_at is not null
         then greatest(0, datediff('day', o.promised_date, cast(o.delivered_at as date))) end as late_days,
    datediff('minute', o.created_at, o.delivered_at) / 60.0 as lead_time_hours,
    ch.commission_rate,
    o.shipment_ref,
    o.last_lsn
from {{ ref('stg_oms__orders') }} o
left join lines l using (order_id)
left join {{ ref('dim_channel') }} ch on ch.channel_id = o.channel
left join {{ ref('dim_customer') }} c
       on c.customer_id = o.customer_id and o.created_at >= c.valid_from and o.created_at < c.valid_to
