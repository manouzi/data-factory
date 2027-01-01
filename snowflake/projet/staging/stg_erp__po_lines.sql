SELECT
  num_commande AS po_id,
  CAST(ligne AS INT) AS line_no,
  code_article AS sku,
  CAST(quantite AS INT) AS qty
FROM {{ source('erp', 'po_lines') }}
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY num_commande, ligne ORDER BY _batch_id DESC NULLS LAST) = 1
