-- Journal CDC des commandes, typé. Une ligne = un changement d'état validé dans l'OMS.
-- Dédoublonnage sur le LSN : un lot rejoué (reprise) ne crée pas de doublon.
SELECT
  lsn,
  CAST(commit_ts AS TIMESTAMPNTZ) AS changed_at,
  op,
  order_id,
  status,
  warehouse_id,
  shipment_ref,
  customer_ref AS customer_id,
  channel,
  zone,
  CAST(total_cents AS DOUBLE) / 100.0 AS order_value, /* l'OMS stocke des centimes */
  CAST(discount_pct AS DOUBLE) / 100.0 AS discount_rate,
  campaign_id,
  CAST(promised_date AS DATE) AS promised_date,
  _batch_id,
  _ingested_at,
  _source_file,
  _source_row
FROM {{ source('oms', 'cdc_orders') }}
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY lsn ORDER BY _batch_id) = 1
