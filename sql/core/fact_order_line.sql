-- Fait « ligne de commande ». Le chiffre d'affaires est reconnu à l'EXPÉDITION (date de sortie de stock),
-- le coût des ventes au coût standard de l'article valable ce jour-là (jointure « à date » sur la SCD2).
select
    l.order_id,
    l.line_no,
    l.sku,
    pc.product_sk                                   as product_sk_at_order,
    ps.product_sk                                   as product_sk_at_shipment,
    o.created_date,
    o.shipped_date,
    o.warehouse_id,
    o.channel_id,
    l.qty,
    l.unit_price,
    l.qty * l.unit_price                            as amount,
    ps.unit_cost,
    l.qty * ps.unit_cost                            as cost_amount,
    l.qty * l.unit_price * coalesce(o.commission_rate, 0) as commission_amount,
    pc.category_id
from {{ ref('stg_oms__order_lines') }} l
join {{ ref('fact_order') }} o using (order_id)
left join {{ ref('dim_product') }} pc
       on pc.sku = l.sku and o.created_date between pc.valid_from and pc.valid_to
left join {{ ref('dim_product') }} ps
       on ps.sku = l.sku and o.shipped_date between ps.valid_from and ps.valid_to
