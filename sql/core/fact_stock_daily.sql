-- Photo du stock en fin de journée, par entrepôt et par article.
-- physique (WMS) = cumul des mouvements ; réservé (OMS) = commandes affectées non expédiées ;
-- en attente (OMS) = quantités des commandes en attente de stock. Valeur au coût standard du jour (SCD2).
with days as (
    select date_day, date_day + interval 1 day as eod from {{ ref('dim_date') }}
),
pairs as (
    select distinct warehouse_id, sku from {{ ref('stg_wms__stock_movements') }}
),
mv as (
    select warehouse_id, sku, cast(moved_at as date) as d, sum(qty) as qty
    from {{ ref('stg_wms__stock_movements') }} group by all
),
on_hand as (
    select p.warehouse_id, p.sku, d.date_day,
        sum(coalesce(mv.qty, 0)) over (partition by p.warehouse_id, p.sku order by d.date_day) as on_hand
    from pairs p
    cross join days d
    left join mv on mv.warehouse_id = p.warehouse_id and mv.sku = p.sku and mv.d = d.date_day
),
lines as (
    select o.warehouse_id, l.sku, l.qty, o.allocated_at, o.shipped_at, o.backordered_at, o.cancelled_at
    from {{ ref('stg_oms__order_lines') }} l join {{ ref('stg_oms__orders') }} o using (order_id)
),
reserved as (
    select d.date_day, l.warehouse_id, l.sku, sum(l.qty) as reserved
    from lines l join days d
      on l.allocated_at < d.eod and (l.shipped_at is null or l.shipped_at >= d.eod)
    group by all
),
backordered as (
    select d.date_day, l.warehouse_id, l.sku, sum(l.qty) as backorder_qty
    from lines l join days d
      on l.backordered_at < d.eod
     and (l.allocated_at is null or l.allocated_at >= d.eod)
     and (l.cancelled_at is null or l.cancelled_at >= d.eod)
    group by all
)
select
    h.date_day,
    h.warehouse_id,
    h.sku,
    p.product_sk,
    h.on_hand,
    coalesce(r.reserved, 0)                          as reserved,
    h.on_hand - coalesce(r.reserved, 0)              as available,
    coalesce(b.backorder_qty, 0)                     as backorder_qty,
    h.on_hand * p.unit_cost                          as stock_value,
    (h.on_hand - coalesce(r.reserved, 0) <= 0 and coalesce(b.backorder_qty, 0) > 0) as is_stockout
from on_hand h
left join reserved r using (date_day, warehouse_id, sku)
left join backordered b using (date_day, warehouse_id, sku)
left join {{ ref('dim_product') }} p on p.sku = h.sku and h.date_day between p.valid_from and p.valid_to
