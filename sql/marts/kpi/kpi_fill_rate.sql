-- Taux de service : part des premières tentatives d'affectation servies immédiatement sur stock.
-- Numérateur : commandes affectées du premier coup, datées de leur affectation (order.allocated).
-- Dénominateur : ces mêmes commandes + les commandes mises en attente à leur première tentative, datées de
-- leur mise en attente (order.backordered). Succès et échec sont datés par l'événement de la même tentative :
-- le taux d'un jour est toujours <= 1 (définition du moteur 1.3.0). Les déblocages ultérieurs ne comptent pas.
with first_ok as (
    select cast(allocated_at as date) as date_day, count(*) as n from {{ ref('fact_order') }}
    where is_first_time_allocated group by 1
),
first_ko as (
    select cast(backordered_at as date) as date_day, count(*) as n from {{ ref('fact_order') }}
    where backordered_at is not null group by 1
)
select 'fill_rate' as kpi_id, d.date_day,
       coalesce(a.n, 0)::double as numerator,
       (coalesce(a.n, 0) + coalesce(b.n, 0))::double as denominator,
       coalesce(a.n, 0) / nullif(coalesce(a.n, 0) + coalesce(b.n, 0), 0) as value
from {{ ref('dim_date') }} d
left join first_ok a using (date_day) left join first_ko b using (date_day)
