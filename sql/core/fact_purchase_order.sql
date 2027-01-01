-- Fait « commande d'achat » : délais fournisseurs et ponctualité.
with l as (
    select po_id, count(*) as n_lines, sum(qty) as line_units from {{ ref('stg_erp__po_lines') }} group by po_id
)
select
    p.po_id,
    p.supplier_id,
    p.warehouse_id,
    p.sent_at,
    cast(p.sent_at as date)                              as sent_date,
    p.expected_at,
    p.arrived_at,
    cast(p.arrived_at as date)                           as arrived_date,
    p.received_at,
    p.status,
    p.units,
    l.n_lines,
    l.line_units,
    p.lead_days                                          as planned_lead_days,
    datediff('minute', p.sent_at, p.arrived_at) / 1440.0 as actual_lead_days,
    -- à l'heure = arrivée au plus tard le jour confirmé par le fournisseur (expected_at = date confirmée)
    case when p.arrived_at is not null then cast(p.arrived_at as date) <= cast(p.expected_at as date) end as is_on_time,
    case when p.arrived_at is not null then greatest(0, datediff('day', cast(p.expected_at as date), cast(p.arrived_at as date))) end as late_days,
    p.delay_reason
from {{ ref('stg_erp__purchase_orders') }} p
left join l using (po_id)
