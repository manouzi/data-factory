-- Tâches de préparation : dernière version connue (extraction par updated_at).
SELECT
  t.task_id,
  t.order_ref AS order_id,
  s.warehouse_id,
  t.n_lines,
  t.units,
  CAST(t.created_at AS TIMESTAMPNTZ) AS created_at,
  CAST(t.completed_at AS TIMESTAMPNTZ) AS completed_at,
  t.status,
  CAST(t.updated_at AS TIMESTAMPNTZ) AS updated_at,
  t._batch_id
FROM {{ source('wms', 'pick_tasks') }} AS t
LEFT JOIN {{ ref('map_sites') }} AS s
  ON s.site_code = t.site_code
QUALIFY
  ROW_NUMBER() OVER (
    PARTITION BY t.task_id
    ORDER BY t.updated_at DESC NULLS LAST, t._batch_id DESC NULLS LAST
  ) = 1
