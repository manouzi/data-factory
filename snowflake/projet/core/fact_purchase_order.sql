-- Fait « commande d'achat » : délais fournisseurs et ponctualité.
WITH l AS (
  SELECT
    po_id,
    COUNT(*) AS n_lines,
    SUM(qty) AS line_units
  FROM {{ ref('stg_erp__po_lines') }}
  GROUP BY
    po_id
)
SELECT
  p.po_id,
  p.supplier_id,
  p.warehouse_id,
  p.sent_at,
  CAST(p.sent_at AS DATE) AS sent_date,
  p.expected_at,
  p.arrived_at,
  CAST(p.arrived_at AS DATE) AS arrived_date,
  p.received_at,
  p.status,
  p.units,
  l.n_lines,
  l.line_units,
  p.lead_days AS planned_lead_days,
  CAST(DATEDIFF(MINUTE, p.sent_at, p.arrived_at) AS DOUBLE) / 1440.0 AS actual_lead_days,
  CASE
    WHEN NOT p.arrived_at IS NULL
    THEN CAST(p.arrived_at AS DATE) <= CAST(p.expected_at AS DATE)
  END AS is_on_time, /* à l'heure = arrivée au plus tard le jour confirmé par le fournisseur (expected_at = date confirmée) */
  CASE
    WHEN NOT p.arrived_at IS NULL
    THEN GREATEST_IGNORE_NULLS(0, DATEDIFF(DAY, CAST(p.expected_at AS DATE), CAST(p.arrived_at AS DATE)))
  END AS late_days,
  p.delay_reason
FROM {{ ref('stg_erp__purchase_orders') }} AS p
LEFT JOIN l
  USING (po_id)
