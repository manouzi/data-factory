-- Entrepôts : identifiant du SI (W-xxx), code WMS et caractéristiques.
select
    warehouse_id,
    site_code                  as wms_site_code,
    site_name                  as warehouse_name,
    zone_code                  as zone_id,
    storage_capacity_units,
    open_days,
    carrier_cutoff_hour
from {{ ref('stg_wms__sites') }}
