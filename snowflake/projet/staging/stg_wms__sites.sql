-- Sites du WMS (dernier instantané).
SELECT
  s.site_code,
  m.warehouse_id,
  s.site_name,
  s.zone_code,
  s.storage_capacity_units,
  s.open_days,
  s.carrier_cutoff_hour
FROM {{ source('wms', 'sites') }} AS s
LEFT JOIN {{ ref('map_sites') }} AS m
  ON m.site_code = s.site_code
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY s.site_code ORDER BY s._batch_id DESC NULLS LAST) = 1
