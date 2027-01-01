-- Clients actifs en fin de journée (fiches CRM non perdues).
select 'active_customers' as kpi_id, date_day, active_customers::double as numerator, null::double as denominator,
       active_customers::double as value
from {{ ref('fact_customer_daily') }}
