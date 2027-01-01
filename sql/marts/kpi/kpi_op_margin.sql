-- Marge opérationnelle = résultat opérationnel / chiffre d'affaires.
-- Résultat = CA − coût des ventes − transport − commissions − avoirs − coût de possession du stock (taux annuel de la finance, var holding_rate)
--            − charges analytiques de l'ERP (paie, intérim, service client, marketing, structure).
with ol as (
    select shipped_date as date_day, sum(amount) as revenue, sum(cost_amount) as cogs, sum(commission_amount) as commission
    from {{ ref('fact_order_line') }} where shipped_date is not null group by 1
),
tr as (select pickup_date as date_day, sum(billed_amount) as shipping from {{ ref('fact_shipment') }} group by 1),
rf as (select refund_date as date_day, sum(amount) as refunds from {{ ref('fact_refund') }} group by 1),
st as (select date_day, sum(stock_value) * {{ var('holding_rate') }} / 365 as holding from {{ ref('fact_stock_daily') }} group by 1),
gl as (select date_day, sum(amount) as overheads from {{ ref('fact_cost_daily') }} group by 1),
pnl as (
    select d.date_day,
        coalesce(ol.revenue, 0) as revenue,
        coalesce(ol.revenue, 0) - coalesce(ol.cogs, 0) - coalesce(tr.shipping, 0) - coalesce(ol.commission, 0)
          - coalesce(rf.refunds, 0) - coalesce(st.holding, 0) - coalesce(gl.overheads, 0) as op_profit
    from {{ ref('dim_date') }} d
    left join ol using (date_day) left join tr using (date_day) left join rf using (date_day)
    left join st using (date_day) left join gl using (date_day)
)
select 'op_margin' as kpi_id, date_day, op_profit as numerator, revenue as denominator,
       op_profit / nullif(revenue, 0) as value
from pnl
