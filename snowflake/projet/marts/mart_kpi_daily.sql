-- Tous les KPI, un par ligne et par jour (format « long », facile à filtrer, tracer et réconcilier).
SELECT
  *
FROM {{ ref('kpi_revenue') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_orders') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_avg_basket') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_otd_rate') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_fill_rate') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_stock_days') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_stockout_skus') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_response_hours') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_claim_rate') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_satisfaction') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_cost_per_parcel') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_op_margin') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_active_customers') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_churn_rate') }}
UNION ALL
SELECT
  *
FROM {{ ref('kpi_supplier_otd') }}
