-- Mouvements de stock : codes de site WMS traduits en identifiants d'entrepôt du SI (table de correspondance).
select
    m.movement_id,
    s.warehouse_id,
    m.site_code,
    m.sku,
    m.qty,
    r.reason,
    m.reason_code,
    m.ref,
    cast(m.moved_at as timestamp)    as moved_at,
    cast(m.recorded_at as timestamp) as recorded_at,
    m._batch_id,
    m._source_file,
    m._source_row
from {{ source('wms', 'stock_movements') }} m
left join {{ ref('map_sites') }} s on s.site_code = m.site_code
left join {{ ref('map_movement_reasons') }} r on r.reason_code = m.reason_code
qualify row_number() over (partition by m.movement_id order by m._batch_id) = 1
