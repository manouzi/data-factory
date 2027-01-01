SELECT
  refund_id,
  order_id,
  refunded_at,
  CAST(refunded_at AS DATE) AS refund_date,
  amount,
  reason
FROM {{ ref('stg_erp__credit_notes') }}
