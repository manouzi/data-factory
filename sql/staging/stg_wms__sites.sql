-- Sites du WMS (dernier instantané).
select
    s.site_code,
    m.warehouse_id,
    s.site_name,
    s.zone_code,
    s.storage_capacity_units,
    s.open_days,
    s.carrier_cutoff_hour
from {{ source('wms', 'sites') }} s
left join {{ ref('map_sites') }} m on m.site_code = s.site_code
qualify row_number() over (partition by s.site_code order by s._batch_id desc) = 1
