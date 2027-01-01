-- Instantanés quotidiens du référentiel articles, typés (virgule décimale, dates jj/mm/aaaa).
-- Une ligne = un article tel que publié un soir donné : c'est la matière première de la SCD2.
SELECT
  CAST(TO_TIMESTAMP(REGEXP_SUBSTR(_source_file, '(\\d{8})', 1, 1, 'c', 1), 'yyyymmDD') AS DATE) AS snapshot_date,
  code_article AS sku,
  libelle AS product_name,
  famille AS category_id,
  fournisseur AS supplier_id,
  CAST(REPLACE(prix_vente, ',', '.') AS DOUBLE) AS list_price,
  CAST(REPLACE(prix_achat, ',', '.') AS DOUBLE) AS unit_cost,
  CAST(REPLACE(poids_kg, ',', '.') AS DOUBLE) AS weight_kg,
  classe_abc AS abc_class,
  CAST(TO_TIMESTAMP(date_creation, 'DD/mm/yyyy') AS DATE) AS created_date,
  CAST(TO_TIMESTAMP(date_modif, 'DD/mm/yyyy') AS DATE) AS modified_date,
  _batch_id,
  _source_file,
  _source_row
FROM {{ source('erp', 'items') }}
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY code_article, snapshot_date ORDER BY _batch_id DESC NULLS LAST) = 1
