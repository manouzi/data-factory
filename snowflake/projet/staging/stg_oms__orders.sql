-- État courant de chaque commande, reconstruit à partir du journal CDC.
-- L'en-tête vient de l'INSERT (op = 'c') ; chaque statut fournit son horodatage.
WITH changes AS (
  SELECT
    *
  FROM {{ ref('stg_oms__order_changes') }}
), header AS (
  SELECT
    *
  FROM changes
  WHERE
    op = 'c'
), timeline AS (
  SELECT
    order_id,
    MIN(IFF(status = 'validated', changed_at, NULL)) AS validated_at,
    MIN(IFF(status = 'rejected', changed_at, NULL)) AS rejected_at,
    MIN(IFF(status = 'backordered', changed_at, NULL)) AS backordered_at,
    MAX(IFF(status = 'allocated', changed_at, NULL)) AS allocated_at,
    MIN(IFF(status = 'picked', changed_at, NULL)) AS picked_at,
    MIN(IFF(status = 'shipped', changed_at, NULL)) AS shipped_at,
    MIN(IFF(status = 'delivered', changed_at, NULL)) AS delivered_at,
    MIN(IFF(status = 'cancelled', changed_at, NULL)) AS cancelled_at,
    MAX_BY(status, lsn) AS status,
    MAX_BY(warehouse_id, IFF(NOT warehouse_id IS NULL, lsn, NULL)) AS warehouse_id,
    MAX(shipment_ref) AS shipment_ref,
    MAX(changed_at) AS updated_at,
    MAX(lsn) AS last_lsn,
    COUNT(*) AS n_changes
  FROM changes
  GROUP BY
    order_id
)
SELECT
  h.order_id,
  h.customer_id,
  h.channel,
  h.zone,
  h.order_value,
  h.discount_rate,
  h.campaign_id,
  h.promised_date,
  h.changed_at AS created_at,
  t.validated_at,
  t.rejected_at,
  t.backordered_at,
  t.allocated_at,
  t.picked_at,
  t.shipped_at,
  t.delivered_at,
  t.cancelled_at,
  t.status,
  t.warehouse_id,
  t.shipment_ref,
  t.updated_at,
  t.last_lsn,
  t.n_changes
FROM header AS h
JOIN timeline AS t
  USING (order_id)
