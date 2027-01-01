-- Complétude : chaque commande créée selon le flux d'événements existe dans l'OMS répliqué, et inversement.
-- severity: error
-- owner: DATA
WITH ev AS (
  SELECT DISTINCT
    entity_id AS order_id
  FROM {{ ref('stg_app__events') }}
  WHERE
    event_type = 'order.created'
)
SELECT
  COALESCE(ev.order_id, o.order_id) AS order_id,
  NOT ev.order_id IS NULL AS dans_evenements,
  NOT o.order_id IS NULL AS dans_oms
FROM ev
FULL JOIN {{ ref('fact_order') }} AS o
  USING (order_id)
WHERE
  ev.order_id IS NULL OR o.order_id IS NULL
