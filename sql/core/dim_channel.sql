select channel_id, channel_name, commission_rate, promise_days
from {{ ref('stg_erp__channels') }}
