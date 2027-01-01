-- Fait « ligne de commande ». Le chiffre d'affaires est reconnu à l'EXPÉDITION (date de sortie de stock),
-- le coût des ventes au coût standard de l'article valable ce jour-là (jointure « à date » sur la SCD2).
SELECT
  l.order_id,
  l.line_no,
  l.sku,
  pc.product_sk AS product_sk_at_order,
  ps.product_sk AS product_sk_at_shipment,
  o.created_date,
  o.shipped_date,
  o.warehouse_id,
  o.channel_id,
  l.qty,
  l.unit_price,
  l.qty * l.unit_price AS amount,
  ps.unit_cost,
  l.qty * ps.unit_cost AS cost_amount,
  l.qty * l.unit_price * COALESCE(o.commission_rate, 0) AS commission_amount,
  pc.category_id
FROM {{ ref('stg_oms__order_lines') }} AS l
JOIN {{ ref('fact_order') }} AS o
  USING (order_id)
LEFT JOIN {{ ref('dim_product') }} AS pc
  ON pc.sku = l.sku AND o.created_date BETWEEN pc.valid_from AND pc.valid_to
LEFT JOIN {{ ref('dim_product') }} AS ps
  ON ps.sku = l.sku AND o.shipped_date BETWEEN ps.valid_from AND ps.valid_to
