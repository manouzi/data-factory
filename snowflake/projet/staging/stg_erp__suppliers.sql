SELECT
  code_fournisseur AS supplier_id,
  raison_sociale AS supplier_name,
  origine AS origin,
  CAST(REPLACE(delai_jours, ',', '.') AS DOUBLE) AS lead_days,
  CAST(REPLACE(fiabilite, ',', '.') AS DOUBLE) AS reliability,
  CAST(minimum_commande AS INT) AS moq
FROM {{ source('erp', 'suppliers') }}
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY code_fournisseur ORDER BY _batch_id DESC NULLS LAST) = 1
