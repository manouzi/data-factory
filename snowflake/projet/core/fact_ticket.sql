-- Fait « ticket » (réclamations), rattaché à la date de livraison de la commande concernée.
SELECT
  t.ticket_id,
  t.order_id,
  t.customer_id,
  t.reason,
  t.created_at,
  CAST(t.created_at AS DATE) AS created_date,
  t.answered_at,
  CAST(t.answered_at AS DATE) AS answered_date,
  t.resolved_at,
  t.outcome,
  t.status,
  CAST(DATEDIFF(MINUTE, t.created_at, t.answered_at) AS DOUBLE) / 60.0 AS response_hours,
  o.delivered_date AS order_delivered_date
FROM {{ ref('stg_hdk__tickets') }} AS t
LEFT JOIN {{ ref('fact_order') }} AS o
  USING (order_id)
