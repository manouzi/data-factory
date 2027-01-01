-- Règle métier : le total des avoirs commerciaux d'une commande ne dépasse pas sa valeur.
-- Les pénalités de retard contractuelles (clients B2B, moteur 1.2.0) sont exclues : elles s'ajoutent
-- légitimement à un remboursement intégral (ex. ref-90j, graine 42 : CMD-0037813 livrée en retard puis
-- endommagée, 16,91 ƒ de pénalité + 563,55 ƒ de remboursement pour une commande de 563,55 ƒ).
-- severity: warn
-- owner: SAV
select r.order_id, sum(r.amount) as refunded, any_value(o.order_value) as order_value
from {{ ref('fact_refund') }} r join {{ ref('fact_order') }} o using (order_id)
where r.reason not like 'pénalité%'
group by r.order_id
having sum(r.amount) > any_value(o.order_value) + 0.01
