-- Cohérence entre systèmes : les sorties de stock du WMS (SHIP) d'une commande égalent ses quantités commandées.
-- Un écart signale une double saisie, un mouvement perdu ou une commande modifiée après expédition.
-- severity: error
-- owner: LOG
WITH wms AS (
  SELECT
    ref AS order_id,
    -SUM(qty) AS shipped_units
  FROM {{ ref('stg_wms__stock_movements') }}
  WHERE
    reason_code = 'SHIP'
  GROUP BY
    1
), oms AS (
  SELECT
    order_id,
    units
  FROM {{ ref('fact_order') }}
  WHERE
    NOT shipped_at IS NULL
)
SELECT
  COALESCE(wms.order_id, oms.order_id) AS order_id,
  oms.units,
  wms.shipped_units
FROM wms
FULL JOIN oms
  USING (order_id)
WHERE
  COALESCE(oms.units, -1) <> COALESCE(wms.shipped_units, -1)
