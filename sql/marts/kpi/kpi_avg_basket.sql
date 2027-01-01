-- Panier moyen : valeur commandée / commandes créées (vue « prise de commande », pas « facturation »).
select 'avg_basket' as kpi_id, d.date_day, sum(f.order_value) as numerator, count(f.order_id)::double as denominator,
       sum(f.order_value) / nullif(count(f.order_id), 0) as value
from {{ ref('dim_date') }} d left join {{ ref('fact_order') }} f on f.created_date = d.date_day
group by d.date_day
