-- Plausibilité : le prix unitaire d'une ligne reste entre 30 % et 150 % du prix catalogue
-- (remises de campagne comprises). Hors de cette plage : erreur d'unité ou de saisie.
-- severity: error
-- owner: COM
select l.order_id, l.line_no, l.sku, l.unit_price, p.list_price
from {{ ref('fact_order_line') }} l
join {{ ref('dim_product') }} p on p.product_sk = l.product_sk_at_order
where l.unit_price > 1.5 * p.list_price or l.unit_price < 0.3 * p.list_price
