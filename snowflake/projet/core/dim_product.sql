-- Dimension produit historisée (SCD de type 2).
-- Méthode « îlots » : on compare chaque instantané au précédent ; un changement d'un attribut suivi
-- ouvre une nouvelle version. valid_from de la 1re version = date de création de l'article dans l'ERP.
WITH snap AS (
  SELECT
    *,
    MD5(
      CONCAT_WS(
        '|',
        COALESCE(CAST(product_name AS VARCHAR), ''),
        COALESCE(CAST(category_id AS VARCHAR), ''),
        COALESCE(CAST(supplier_id AS VARCHAR), ''),
        COALESCE(CAST(list_price AS VARCHAR), ''),
        COALESCE(CAST(unit_cost AS VARCHAR), ''),
        COALESCE(CAST(weight_kg AS VARCHAR), ''),
        COALESCE(CAST(abc_class AS VARCHAR), '')
      )
    ) AS attr_hash
  FROM {{ ref('stg_erp__items') }}
), flagged AS (
  SELECT
    *,
    CASE
      WHEN LAG(attr_hash) OVER (PARTITION BY sku ORDER BY snapshot_date) IS DISTINCT FROM attr_hash
      THEN 1
      ELSE 0
    END AS is_change
  FROM snap
), islands AS (
  SELECT
    *,
    SUM(is_change) OVER (PARTITION BY sku ORDER BY snapshot_date) AS version_no
  FROM flagged
), versions AS (
  SELECT
    sku,
    version_no,
    MIN(snapshot_date) AS first_seen,
    ANY_VALUE(product_name) IGNORE NULLS AS product_name,
    ANY_VALUE(category_id) IGNORE NULLS AS category_id,
    ANY_VALUE(supplier_id) IGNORE NULLS AS supplier_id,
    ANY_VALUE(list_price) IGNORE NULLS AS list_price,
    ANY_VALUE(unit_cost) IGNORE NULLS AS unit_cost,
    ANY_VALUE(weight_kg) IGNORE NULLS AS weight_kg,
    ANY_VALUE(abc_class) IGNORE NULLS AS abc_class,
    MIN(created_date) AS created_date,
    ANY_VALUE(attr_hash) IGNORE NULLS AS attr_hash
  FROM islands
  GROUP BY
    sku,
    version_no
)
SELECT
  sku || '#' || version_no AS product_sk,
  sku,
  version_no,
  product_name,
  category_id,
  supplier_id,
  list_price,
  unit_cost,
  weight_kg,
  abc_class,
  CASE WHEN version_no = 1 THEN created_date ELSE first_seen END AS valid_from,
  COALESCE(
    LEAD(first_seen) OVER (PARTITION BY sku ORDER BY version_no) - 1,
    CAST('9999-12-31' AS DATE)
  ) AS valid_to,
  LEAD(first_seen) OVER (PARTITION BY sku ORDER BY version_no) IS NULL AS is_current,
  attr_hash
FROM versions
