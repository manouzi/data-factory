-- Base clients en fin de journée : clients créés avant la fin du jour et non perdus à cette heure-là.
with d as (select date_day, date_day + interval 1 day as eod from {{ ref('dim_date') }}),
c as (select customer_id, created_at, churned_at from {{ ref('dim_customer') }} where is_current)
select
    d.date_day,
    count(*) filter (where c.created_at < d.eod and (c.churned_at is null or c.churned_at >= d.eod))            as active_customers,
    count(*) filter (where c.churned_at >= d.date_day and c.churned_at < d.eod)                                  as churned,
    count(*) filter (where c.created_at >= d.date_day and c.created_at < d.eod)                                  as acquired,
    count(*) filter (where c.created_at < d.date_day and (c.churned_at is null or c.churned_at >= d.date_day))  as active_start
from d cross join c
group by d.date_day
