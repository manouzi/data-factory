-- Tableau de bord par département : chaque KPI rattaché à son propriétaire, comparé à ses seuils.
select
    c.owner                                     as dept,
    k.date_day,
    k.kpi_id,
    c.name                                      as kpi_name,
    c.unit,
    k.value,
    c.target,
    c.direction,
    case
        when k.value is null then 'sans donnée'
        when c.direction = 'higher' and k.value >= c.target then 'conforme'
        when c.direction = 'higher' and k.value >= c.alert then 'à surveiller'
        when c.direction = 'lower'  and k.value <= c.target then 'conforme'
        when c.direction = 'lower'  and k.value <= c.alert then 'à surveiller'
        when c.target is null then 'suivi'
        else 'alerte'
    end                                         as status
from {{ ref('mart_kpi_daily') }} k
join {{ ref('kpi_catalog') }} c on c.kpi_id = k.kpi_id
