-- Fait « colis » vu par le transporteur (TMS), rapproché de la commande (OMS).
WITH s AS (
  SELECT
    tracking_no,
    ANY_VALUE(order_id) IGNORE NULLS AS order_id,
    ANY_VALUE(warehouse_id) IGNORE NULLS AS warehouse_id,
    MIN(IFF(event = 'PICKUP', event_at, NULL)) AS picked_up_at,
    MAX(IFF(event = 'DELIVERED', event_at, NULL)) AS delivered_at,
    COUNT_IF(event = 'FAILED') AS failed_attempts,
    MAX(weight_kg) AS weight_kg,
    SUM(IFF(event = 'PICKUP', parcels, NULL)) AS parcels,
    SUM(IFF(event = 'PICKUP', billed_amount, NULL)) AS billed_amount
  FROM {{ ref('stg_tms__tracking_events') }}
  GROUP BY
    tracking_no
)
SELECT
  s.tracking_no,
  s.order_id,
  s.warehouse_id,
  s.picked_up_at,
  CAST(s.picked_up_at AS DATE) AS pickup_date,
  s.delivered_at,
  CAST(s.delivered_at AS DATE) AS delivered_date,
  s.failed_attempts,
  s.weight_kg,
  s.parcels,
  s.billed_amount,
  o.shipped_at AS oms_shipped_at,
  o.delivered_at AS oms_delivered_at,
  o.promised_date
FROM s
LEFT JOIN {{ ref('fact_order') }} AS o
  USING (order_id)
