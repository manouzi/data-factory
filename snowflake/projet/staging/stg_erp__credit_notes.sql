-- Avoirs : remboursements intégraux, remboursements de retour, gestes commerciaux.
SELECT
  num_avoir AS refund_id,
  commande AS order_id,
  TO_TIMESTAMP(date_avoir, 'DD/mm/yyyy hh24:mi') AS refunded_at,
  CAST(REPLACE(montant, ',', '.') AS DOUBLE) AS amount,
  motif AS reason,
  _batch_id,
  _source_file,
  _source_row
FROM {{ source('erp', 'credit_notes') }}
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY num_avoir ORDER BY _batch_id) = 1
