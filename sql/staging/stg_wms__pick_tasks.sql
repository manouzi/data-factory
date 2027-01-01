-- Tâches de préparation : dernière version connue (extraction par updated_at).
select
    t.task_id,
    t.order_ref                       as order_id,
    s.warehouse_id,
    t.n_lines,
    t.units,
    cast(t.created_at as timestamp)   as created_at,
    cast(t.completed_at as timestamp) as completed_at,
    t.status,
    cast(t.updated_at as timestamp)   as updated_at,
    t._batch_id
from {{ source('wms', 'pick_tasks') }} t
left join {{ ref('map_sites') }} s on s.site_code = t.site_code
qualify row_number() over (partition by t.task_id order by t.updated_at desc, t._batch_id desc) = 1
