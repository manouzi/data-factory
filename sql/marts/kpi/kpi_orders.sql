-- Commandes créées dans la journée (y compris celles rejetées ensuite au paiement).
select 'orders' as kpi_id, d.date_day, count(f.order_id)::double as numerator, null::double as denominator,
       count(f.order_id)::double as value
from {{ ref('dim_date') }} d left join {{ ref('fact_order') }} f on f.created_date = d.date_day
group by d.date_day
