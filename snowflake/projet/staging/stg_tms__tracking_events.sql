-- Scans du transporteur. Sa référence de commande n'a pas de tiret : CMD0000123 → CMD-0000123.
SELECT
  tracking_no,
  'CMD-' || SUBSTRING(order_ref, 4) AS order_id,
  depot AS warehouse_id,
  event,
  TO_TIMESTAMP(event_time, 'yyyy-mm-DD"T"hh24:mi') AS event_at,
  CAST(weight_kg AS DOUBLE) AS weight_kg,
  CAST(nb_colis AS INT) AS parcels,
  CAST(billed_amount AS DOUBLE) AS billed_amount,
  CAST(TO_TIMESTAMP(REGEXP_SUBSTR(_source_file, '(\\d{8})', 1, 1, 'c', 1), 'yyyymmDD') AS DATE) AS file_date,
  _batch_id,
  _source_file,
  _source_row
FROM {{ source('tms', 'tracking_events') }}
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY tracking_no, event, event_time ORDER BY _batch_id) = 1
