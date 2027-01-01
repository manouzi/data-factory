-- Règle métier : le stock physique d'un entrepôt ne peut pas être négatif ; le réservé ne dépasse pas le physique.
-- severity: error
-- owner: APR
SELECT
  date_day,
  warehouse_id,
  sku,
  on_hand,
  reserved
FROM {{ ref('fact_stock_daily') }}
WHERE
  on_hand < 0 OR reserved > on_hand
