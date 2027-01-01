-- Attrition quotidienne : clients perdus dans la journée / clients actifs au début de la journée.
select 'churn_rate' as kpi_id, date_day, churned::double as numerator, active_start::double as denominator,
       churned / nullif(active_start, 0) as value
from {{ ref('fact_customer_daily') }}
