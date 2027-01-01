-- Règle métier : le total des avoirs commerciaux d'une commande ne dépasse pas sa valeur.
-- Les pénalités de retard contractuelles (clients B2B, moteur 1.2.0) sont exclues : elles s'ajoutent
-- légitimement à un remboursement intégral (ex. ref-90j, graine 42 : CMD-0037813 livrée en retard puis
-- endommagée, 16,91 ƒ de pénalité + 563,55 ƒ de remboursement pour une commande de 563,55 ƒ).
-- severity: warn
-- owner: SAV
SELECT
  r.order_id,
  SUM(r.amount) AS refunded,
  ANY_VALUE(o.order_value) IGNORE NULLS AS order_value
FROM {{ ref('fact_refund') }} AS r
JOIN {{ ref('fact_order') }} AS o
  USING (order_id)
WHERE
  r.reason NOT LIKE 'pénalité%'
GROUP BY
  r.order_id
HAVING
  SUM(r.amount) > ANY_VALUE(o.order_value) IGNORE NULLS + 0.01
