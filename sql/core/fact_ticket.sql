-- Fait « ticket » (réclamations), rattaché à la date de livraison de la commande concernée.
select
    t.ticket_id,
    t.order_id,
    t.customer_id,
    t.reason,
    t.created_at,
    cast(t.created_at as date)                                  as created_date,
    t.answered_at,
    cast(t.answered_at as date)                                 as answered_date,
    t.resolved_at,
    t.outcome,
    t.status,
    datediff('minute', t.created_at, t.answered_at) / 60.0      as response_hours,
    o.delivered_date                                            as order_delivered_date
from {{ ref('stg_hdk__tickets') }} t
left join {{ ref('fact_order') }} o using (order_id)
