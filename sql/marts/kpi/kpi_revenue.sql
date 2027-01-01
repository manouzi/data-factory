-- Chiffre d'affaires reconnu à l'expédition (ƒ HT, après remise).
select 'revenue' as kpi_id, d.date_day,
       coalesce(sum(f.amount), 0) as numerator, null::double as denominator, coalesce(sum(f.amount), 0) as value
from {{ ref('dim_date') }} d left join {{ ref('fact_order_line') }} f on f.shipped_date = d.date_day
group by d.date_day
