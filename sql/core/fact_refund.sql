select
    refund_id, order_id, refunded_at, cast(refunded_at as date) as refund_date, amount, reason
from {{ ref('stg_erp__credit_notes') }}
