select supplier_id, supplier_name, origin, lead_days, reliability, moq
from {{ ref('stg_erp__suppliers') }}
