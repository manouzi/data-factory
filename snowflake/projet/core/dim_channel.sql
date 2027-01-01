SELECT
  channel_id,
  channel_name,
  commission_rate,
  promise_days
FROM {{ ref('stg_erp__channels') }}
