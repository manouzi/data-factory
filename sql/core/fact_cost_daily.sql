-- Charges quotidiennes par centre de coût (comptabilité analytique de l'ERP).
select entry_date as date_day, cost_center, account, label, amount
from {{ ref('stg_erp__gl_entries') }}
