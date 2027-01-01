-- Tous les KPI, un par ligne et par jour (format « long », facile à filtrer, tracer et réconcilier).
select * from {{ ref('kpi_revenue') }}
union all by name select * from {{ ref('kpi_orders') }}
union all by name select * from {{ ref('kpi_avg_basket') }}
union all by name select * from {{ ref('kpi_otd_rate') }}
union all by name select * from {{ ref('kpi_fill_rate') }}
union all by name select * from {{ ref('kpi_stock_days') }}
union all by name select * from {{ ref('kpi_stockout_skus') }}
union all by name select * from {{ ref('kpi_response_hours') }}
union all by name select * from {{ ref('kpi_claim_rate') }}
union all by name select * from {{ ref('kpi_satisfaction') }}
union all by name select * from {{ ref('kpi_cost_per_parcel') }}
union all by name select * from {{ ref('kpi_op_margin') }}
union all by name select * from {{ ref('kpi_active_customers') }}
union all by name select * from {{ ref('kpi_churn_rate') }}
union all by name select * from {{ ref('kpi_supplier_otd') }}
