SELECT
  supplier_id,
  supplier_name,
  origin,
  lead_days,
  reliability,
  moq
FROM {{ ref('stg_erp__suppliers') }}
