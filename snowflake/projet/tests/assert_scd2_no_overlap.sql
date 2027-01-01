-- Historisation : les versions d'un même article ne se chevauchent pas et ne laissent pas de trou.
-- severity: error
-- owner: DATA
SELECT
  sku,
  version_no,
  valid_from,
  valid_to,
  LEAD(valid_from) OVER (PARTITION BY sku ORDER BY version_no) AS next_from
FROM {{ ref('dim_product') }}
QUALIFY
  NOT next_from IS NULL AND next_from <> valid_to + 1
