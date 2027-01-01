-- Couverture de stock en jours : valeur du stock en fin de journée / coût des ventes moyen
-- (moyenne glissante du jour et des 7 jours précédents, comme la convention de gestion d'Ostral).
with stock as (
    select date_day, sum(stock_value) as stock_value from {{ ref('fact_stock_daily') }} group by date_day
),
cogs as (
    select d.date_day, coalesce(sum(f.cost_amount), 0) as cogs
    from {{ ref('dim_date') }} d left join {{ ref('fact_order_line') }} f on f.shipped_date = d.date_day
    group by d.date_day
),
w as (
    select c.date_day, s.stock_value,
           avg(c.cogs) over (order by c.date_day rows between 7 preceding and current row) as avg_cogs
    from cogs c join stock s using (date_day)
)
select 'stock_days' as kpi_id, date_day, stock_value as numerator, avg_cogs as denominator,
       round(stock_value / nullif(avg_cogs, 0), 1) as value
from w
