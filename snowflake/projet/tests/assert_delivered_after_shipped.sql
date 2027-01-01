-- Règle métier : une commande n'est jamais livrée avant d'avoir été expédiée, ni expédiée avant d'être préparée.
-- severity: error
-- owner: LOG
SELECT
  order_id,
  picked_at,
  shipped_at,
  delivered_at
FROM {{ ref('fact_order') }}
WHERE
  (
    NOT delivered_at IS NULL
    AND (
      shipped_at IS NULL OR delivered_at < shipped_at
    )
  )
  OR (
    NOT shipped_at IS NULL AND (
      picked_at IS NULL OR shipped_at < picked_at
    )
  )
