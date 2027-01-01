-- Tickets : chaque export quotidien redonne les tickets modifiés ; on garde la version la plus récente.
SELECT
  "N° ticket" AS ticket_id,
  "Commande" AS order_id,
  "Client" AS customer_id,
  "Motif" AS reason,
  TO_TIMESTAMP("Créé le", 'DD/mm/yyyy hh24:mi') AS created_at,
  TO_TIMESTAMP("Répondu le", 'DD/mm/yyyy hh24:mi') AS answered_at,
  TO_TIMESTAMP("Résolu le", 'DD/mm/yyyy hh24:mi') AS resolved_at,
  "Issue" AS outcome,
  "Statut" AS status,
  CAST(TO_TIMESTAMP(REGEXP_SUBSTR(_source_file, '(\\d{8})', 1, 1, 'c', 1), 'yyyymmDD') AS DATE) AS export_date,
  _batch_id,
  _source_file,
  _source_row
FROM {{ source('hdk', 'tickets') }}
QUALIFY
  ROW_NUMBER() OVER (
    PARTITION BY "N° ticket"
    ORDER BY export_date DESC NULLS LAST, _batch_id DESC NULLS LAST
  ) = 1
