-- Entrepôts : identifiant du SI (W-xxx), code WMS et caractéristiques.
SELECT
  warehouse_id,
  site_code AS wms_site_code,
  site_name AS warehouse_name,
  zone_code AS zone_id,
  storage_capacity_units,
  open_days,
  carrier_cutoff_hour
FROM {{ ref('stg_wms__sites') }}
