-- Mouvements de stock : codes de site WMS traduits en identifiants d'entrepôt du SI (table de correspondance).
SELECT
  m.movement_id,
  s.warehouse_id,
  m.site_code,
  m.sku,
  m.qty,
  r.reason,
  m.reason_code,
  m.ref,
  CAST(m.moved_at AS TIMESTAMPNTZ) AS moved_at,
  CAST(m.recorded_at AS TIMESTAMPNTZ) AS recorded_at,
  m._batch_id,
  m._source_file,
  m._source_row
FROM {{ source('wms', 'stock_movements') }} AS m
LEFT JOIN {{ ref('map_sites') }} AS s
  ON s.site_code = m.site_code
LEFT JOIN {{ ref('map_movement_reasons') }} AS r
  ON r.reason_code = m.reason_code
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY m.movement_id ORDER BY m._batch_id) = 1
