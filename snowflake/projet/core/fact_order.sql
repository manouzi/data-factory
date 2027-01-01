-- Fait « commande » : une ligne par commande, avec son cycle de vie complet.
WITH lines AS (
  SELECT
    order_id,
    COUNT(*) AS n_lines,
    SUM(qty) AS units,
    SUM(qty * unit_price) AS lines_value
  FROM {{ ref('stg_oms__order_lines') }}
  GROUP BY
    order_id
)
SELECT
  o.order_id,
  o.customer_id,
  c.customer_sk,
  o.channel AS channel_id,
  o.zone AS zone_id,
  o.warehouse_id,
  o.campaign_id,
  o.status,
  o.created_at,
  CAST(o.created_at AS DATE) AS created_date,
  o.validated_at,
  o.rejected_at,
  o.backordered_at,
  o.allocated_at,
  o.picked_at,
  o.shipped_at,
  o.delivered_at,
  o.cancelled_at,
  CAST(o.shipped_at AS DATE) AS shipped_date,
  CAST(o.delivered_at AS DATE) AS delivered_date,
  o.promised_date,
  o.order_value,
  o.discount_rate,
  l.n_lines,
  l.units,
  NOT o.rejected_at IS NULL AS is_rejected,
  (
    NOT o.validated_at IS NULL
    AND o.backordered_at IS NULL
    AND NOT o.allocated_at IS NULL
  ) AS is_first_time_allocated, /* servie du premier coup : validée et affectée sans passer par l'attente de stock */
  CASE
    WHEN NOT o.delivered_at IS NULL
    THEN CAST(o.delivered_at AS DATE) <= o.promised_date
  END AS is_on_time,
  CASE
    WHEN NOT o.delivered_at IS NULL
    THEN GREATEST_IGNORE_NULLS(0, DATEDIFF(DAY, o.promised_date, CAST(o.delivered_at AS DATE)))
  END AS late_days,
  CAST(DATEDIFF(MINUTE, o.created_at, o.delivered_at) AS DOUBLE) / 60.0 AS lead_time_hours,
  ch.commission_rate,
  o.shipment_ref,
  o.last_lsn
FROM {{ ref('stg_oms__orders') }} AS o
LEFT JOIN lines AS l
  USING (order_id)
LEFT JOIN {{ ref('dim_channel') }} AS ch
  ON ch.channel_id = o.channel
LEFT JOIN {{ ref('dim_customer') }} AS c
  ON c.customer_id = o.customer_id
  AND o.created_at >= c.valid_from
  AND o.created_at < c.valid_to
