-- Coût de transport par colis : (facturation colis par colis + capacité réservée hors contrat) / colis enlevés ce jour.
-- Une expédition lourde part en plusieurs colis (30 kg au plus par colis) : on divise par les colis, pas par les expéditions.
with tr as (
    select pickup_date as date_day, sum(billed_amount) as billed, sum(parcels) as parcels
    from {{ ref('fact_shipment') }} where pickup_date is not null group by 1
),
cap as (
    select date_day, sum(amount) as reserved from {{ ref('fact_cost_daily') }} where account = '624200' group by 1
)
select 'cost_per_parcel' as kpi_id, d.date_day,
       coalesce(tr.billed, 0) + coalesce(cap.reserved, 0) as numerator,
       tr.parcels::double as denominator,
       (coalesce(tr.billed, 0) + coalesce(cap.reserved, 0)) / nullif(tr.parcels, 0) as value
from {{ ref('dim_date') }} d left join tr using (date_day) left join cap using (date_day)
