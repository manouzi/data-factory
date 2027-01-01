-- Satisfaction moyenne des clients actifs (score 0-1 calculé par le CRM en fin de période).
-- Le CRM ne publie qu'un instantané : le KPI n'existe que le jour du calcul.
select 'satisfaction' as kpi_id, cast(s.computed_at as date) as date_day, sum(s.score) as numerator,
       count(*)::double as denominator, avg(s.score) as value
from {{ ref('stg_crm__satisfaction') }} s
join {{ ref('dim_customer') }} c on c.customer_id = s.customer_id and c.is_current and c.status = 'actif'
group by 2
