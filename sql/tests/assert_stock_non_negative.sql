-- Règle métier : le stock physique d'un entrepôt ne peut pas être négatif ; le réservé ne dépasse pas le physique.
-- severity: error
-- owner: APR
select date_day, warehouse_id, sku, on_hand, reserved
from {{ ref('fact_stock_daily') }}
where on_hand < 0 or reserved > on_hand
