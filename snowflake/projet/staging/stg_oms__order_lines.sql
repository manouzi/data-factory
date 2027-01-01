-- Lignes de commande : prix convertis de centimes en florins, dernière version par ligne.
SELECT
  order_id,
  line_no,
  sku,
  qty,
  CAST(unit_price_cents AS DOUBLE) / 100.0 AS unit_price,
  CAST(commit_ts AS TIMESTAMPNTZ) AS created_at,
  lsn,
  _batch_id,
  _source_file,
  _source_row
FROM {{ source('oms', 'cdc_order_lines') }}
QUALIFY
  ROW_NUMBER() OVER (
    PARTITION BY order_id, line_no
    ORDER BY lsn DESC NULLS LAST, _batch_id DESC NULLS LAST
  ) = 1
