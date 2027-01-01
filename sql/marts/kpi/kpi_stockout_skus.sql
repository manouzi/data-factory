-- Ruptures : couples (entrepôt, article) sans stock disponible alors que des commandes l'attendent.
select 'stockout_skus' as kpi_id, date_day, count(*) filter (where is_stockout)::double as numerator,
       count(*)::double as denominator, count(*) filter (where is_stockout)::double as value
from {{ ref('fact_stock_daily') }}
group by date_day
