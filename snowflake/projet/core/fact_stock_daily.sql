-- Photo du stock en fin de journée, par entrepôt et par article.
-- physique (WMS) = cumul des mouvements ; réservé (OMS) = commandes affectées non expédiées ;
-- en attente (OMS) = quantités des commandes en attente de stock. Valeur au coût standard du jour (SCD2).
WITH days AS (
  SELECT
    date_day,
    date_day + INTERVAL '1 DAY' AS eod
  FROM {{ ref('dim_date') }}
), pairs AS (
  SELECT DISTINCT
    warehouse_id,
    sku
  FROM {{ ref('stg_wms__stock_movements') }}
), mv AS (
  SELECT
    warehouse_id,
    sku,
    CAST(moved_at AS DATE) AS d,
    SUM(qty) AS qty
  FROM {{ ref('stg_wms__stock_movements') }}
  GROUP BY ALL
), on_hand AS (
  SELECT
    p.warehouse_id,
    p.sku,
    d.date_day,
    SUM(COALESCE(mv.qty, 0)) OVER (PARTITION BY p.warehouse_id, p.sku ORDER BY d.date_day) AS on_hand
  FROM pairs AS p
  CROSS JOIN days AS d
  LEFT JOIN mv
    ON mv.warehouse_id = p.warehouse_id AND mv.sku = p.sku AND mv.d = d.date_day
), lines AS (
  SELECT
    o.warehouse_id,
    l.sku,
    l.qty,
    o.allocated_at,
    o.shipped_at,
    o.backordered_at,
    o.cancelled_at
  FROM {{ ref('stg_oms__order_lines') }} AS l
  JOIN {{ ref('stg_oms__orders') }} AS o
    USING (order_id)
), reserved AS (
  SELECT
    d.date_day,
    l.warehouse_id,
    l.sku,
    SUM(l.qty) AS reserved
  FROM lines AS l
  JOIN days AS d
    ON l.allocated_at < d.eod AND (
      l.shipped_at IS NULL OR l.shipped_at >= d.eod
    )
  GROUP BY ALL
), backordered AS (
  SELECT
    d.date_day,
    l.warehouse_id,
    l.sku,
    SUM(l.qty) AS backorder_qty
  FROM lines AS l
  JOIN days AS d
    ON l.backordered_at < d.eod
    AND (
      l.allocated_at IS NULL OR l.allocated_at >= d.eod
    )
    AND (
      l.cancelled_at IS NULL OR l.cancelled_at >= d.eod
    )
  GROUP BY ALL
)
SELECT
  h.date_day,
  h.warehouse_id,
  h.sku,
  p.product_sk,
  h.on_hand,
  COALESCE(r.reserved, 0) AS reserved,
  h.on_hand - COALESCE(r.reserved, 0) AS available,
  COALESCE(b.backorder_qty, 0) AS backorder_qty,
  h.on_hand * p.unit_cost AS stock_value,
  (
    h.on_hand - COALESCE(r.reserved, 0) <= 0 AND COALESCE(b.backorder_qty, 0) > 0
  ) AS is_stockout
FROM on_hand AS h
LEFT JOIN reserved AS r
  USING (date_day, warehouse_id, sku)
LEFT JOIN backordered AS b
  USING (date_day, warehouse_id, sku)
LEFT JOIN {{ ref('dim_product') }} AS p
  ON p.sku = h.sku AND h.date_day BETWEEN p.valid_from AND p.valid_to
