-- Charges quotidiennes par centre de coût (comptabilité analytique de l'ERP).
SELECT
  entry_date AS date_day,
  cost_center,
  account,
  label,
  amount
FROM {{ ref('stg_erp__gl_entries') }}
