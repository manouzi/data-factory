-- Ponctualité fournisseurs : commandes d'achat arrivées à l'heure prévue / arrivées ce jour.
select 'supplier_otd' as kpi_id, d.date_day,
       count(*) filter (where p.is_on_time)::double as numerator, count(p.po_id)::double as denominator,
       count(*) filter (where p.is_on_time) / nullif(count(p.po_id), 0) as value
from {{ ref('dim_date') }} d left join {{ ref('fact_purchase_order') }} p on p.arrived_date = d.date_day
group by d.date_day
