-- Réalisé du mois comparé aux objectifs saisis par le contrôle de gestion (classeur Excel).
-- Le réalisé d'un mois incomplet est aussi projeté au prorata des jours écoulés.
with days as (
    select month_start, count(*) as days_elapsed from {{ ref('dim_date') }} group by 1
),
actual as (
    select d.month_start,
        sum(k.value) filter (where k.kpi_id = 'revenue') as revenue,
        sum(k.value) filter (where k.kpi_id = 'orders')  as orders,
        sum(k.numerator) filter (where k.kpi_id = 'otd_rate') / nullif(sum(k.denominator) filter (where k.kpi_id = 'otd_rate'), 0) as otd_rate,
        sum(k.numerator) filter (where k.kpi_id = 'op_margin') / nullif(sum(k.denominator) filter (where k.kpi_id = 'op_margin'), 0) as op_margin
    from {{ ref('mart_kpi_daily') }} k join {{ ref('dim_date') }} d using (date_day)
    group by 1
)
select
    t.month_start,
    dd.days_elapsed,
    day(last_day(t.month_start))                              as days_in_month,
    a.revenue, t.revenue_target,
    a.revenue / dd.days_elapsed * day(last_day(t.month_start)) as revenue_projected,
    a.orders, t.orders_target,
    a.otd_rate, t.otd_target,
    a.op_margin, t.op_margin_target
from {{ ref('stg_fin__targets') }} t
left join actual a using (month_start)
left join days dd using (month_start)
