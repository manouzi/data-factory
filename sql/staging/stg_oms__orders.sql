-- État courant de chaque commande, reconstruit à partir du journal CDC.
-- L'en-tête vient de l'INSERT (op = 'c') ; chaque statut fournit son horodatage.
with changes as (
    select * from {{ ref('stg_oms__order_changes') }}
),
header as (
    select * from changes where op = 'c'
),
timeline as (
    select
        order_id,
        min(changed_at) filter (where status = 'validated')   as validated_at,
        min(changed_at) filter (where status = 'rejected')    as rejected_at,
        min(changed_at) filter (where status = 'backordered') as backordered_at,
        max(changed_at) filter (where status = 'allocated')   as allocated_at,
        min(changed_at) filter (where status = 'picked')      as picked_at,
        min(changed_at) filter (where status = 'shipped')     as shipped_at,
        min(changed_at) filter (where status = 'delivered')   as delivered_at,
        min(changed_at) filter (where status = 'cancelled')   as cancelled_at,
        arg_max(status, lsn)                                   as status,
        arg_max(warehouse_id, lsn) filter (where warehouse_id is not null) as warehouse_id,
        max(shipment_ref)                                      as shipment_ref,
        max(changed_at)                                        as updated_at,
        max(lsn)                                               as last_lsn,
        count(*)                                               as n_changes
    from changes
    group by order_id
)
select
    h.order_id,
    h.customer_id,
    h.channel,
    h.zone,
    h.order_value,
    h.discount_rate,
    h.campaign_id,
    h.promised_date,
    h.changed_at as created_at,
    t.validated_at, t.rejected_at, t.backordered_at, t.allocated_at, t.picked_at,
    t.shipped_at, t.delivered_at, t.cancelled_at,
    t.status, t.warehouse_id, t.shipment_ref, t.updated_at, t.last_lsn, t.n_changes
from header h
join timeline t using (order_id)
