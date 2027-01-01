-- Taux de réclamation : tickets ouverts ce jour / commandes livrées ce jour (rapport de deux flux du même jour).
-- Définition de la direction (et du moteur 1.2.0). Elle est lisible au quotidien mais mélange des cohortes :
-- un ticket ouvert aujourd'hui porte souvent sur une livraison d'hier. La vue par cohorte de livraison
-- reste disponible dans core.fact_ticket (order_delivered_date).
with deliv as (
    select delivered_date as date_day, count(*) as delivered from {{ ref('fact_order') }}
    where delivered_date is not null group by 1
),
tk as (
    select created_date as date_day, count(*) as tickets from {{ ref('fact_ticket') }} group by 1
)
select 'claim_rate' as kpi_id, d.date_day, coalesce(tk.tickets, 0)::double as numerator,
       coalesce(deliv.delivered, 0)::double as denominator,
       coalesce(tk.tickets, 0) / nullif(deliv.delivered, 0) as value
from {{ ref('dim_date') }} d left join deliv using (date_day) left join tk using (date_day)
