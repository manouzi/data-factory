-- Intégrité : toute commande a au moins une ligne.
-- severity: error
-- owner: COM
SELECT
  order_id
FROM {{ ref('fact_order') }}
WHERE
  n_lines IS NULL OR n_lines = 0
