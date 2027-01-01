-- Règle métier : une commande n'est jamais livrée avant d'avoir été expédiée, ni expédiée avant d'être préparée.
-- severity: error
-- owner: LOG
select order_id, picked_at, shipped_at, delivered_at
from {{ ref('fact_order') }}
where (delivered_at is not null and (shipped_at is null or delivered_at < shipped_at))
   or (shipped_at is not null and (picked_at is null or shipped_at < picked_at))
