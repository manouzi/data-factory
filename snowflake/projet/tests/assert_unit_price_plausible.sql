-- Plausibilité : le prix unitaire d'une ligne reste entre 30 % et 150 % du prix catalogue
-- (remises de campagne comprises). Hors de cette plage : erreur d'unité ou de saisie.
-- severity: error
-- owner: COM
SELECT
  l.order_id,
  l.line_no,
  l.sku,
  l.unit_price,
  p.list_price
FROM {{ ref('fact_order_line') }} AS l
JOIN {{ ref('dim_product') }} AS p
  ON p.product_sk = l.product_sk_at_order
WHERE
  l.unit_price > 1.5 * p.list_price OR l.unit_price < 0.3 * p.list_price
