-- Ponctualité (OTD) : part des commandes livrées ce jour au plus tard à la date promise.
select 'otd_rate' as kpi_id, d.date_day,
       count(*) filter (where f.is_on_time)::double as numerator, count(f.order_id)::double as denominator,
       count(*) filter (where f.is_on_time) / nullif(count(f.order_id), 0) as value
from {{ ref('dim_date') }} d left join {{ ref('fact_order') }} f on f.delivered_date = d.date_day
group by d.date_day
