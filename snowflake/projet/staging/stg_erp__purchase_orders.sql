-- Commandes d'achat : l'export quotidien ne contient que les commandes modifiées ; on garde le dernier état.
SELECT
  num_commande AS po_id,
  fournisseur AS supplier_id,
  site AS warehouse_id,
  TO_TIMESTAMP(date_envoi, 'DD/mm/yyyy hh24:mi') AS sent_at,
  TO_TIMESTAMP(date_prevue, 'DD/mm/yyyy hh24:mi') AS expected_at,
  TO_TIMESTAMP(date_arrivee, 'DD/mm/yyyy hh24:mi') AS arrived_at,
  TO_TIMESTAMP(date_reception, 'DD/mm/yyyy hh24:mi') AS received_at,
  statut AS status,
  CAST(unites AS INT) AS units,
  CAST(REPLACE(delai_jours, ',', '.') AS DOUBLE) AS lead_days,
  motif_retard AS delay_reason,
  CAST(TO_TIMESTAMP(REGEXP_SUBSTR(_source_file, '(\\d{8})', 1, 1, 'c', 1), 'yyyymmDD') AS DATE) AS export_date,
  _batch_id,
  _source_file
FROM {{ source('erp', 'purchase_orders') }}
QUALIFY
  ROW_NUMBER() OVER (
    PARTITION BY num_commande
    ORDER BY export_date DESC NULLS LAST, _batch_id DESC NULLS LAST
  ) = 1
