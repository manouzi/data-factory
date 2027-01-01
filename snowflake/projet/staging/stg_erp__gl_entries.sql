-- Écritures analytiques de charges. Ces coûts ne sont observables dans aucune transaction opérationnelle.
SELECT
  CAST(TO_TIMESTAMP(date_piece, 'DD/mm/yyyy') AS DATE) AS entry_date,
  compte AS account,
  libelle AS label,
  centre_cout AS cost_center,
  CAST(REPLACE(montant, ',', '.') AS DOUBLE) AS amount,
  _batch_id,
  _source_file
FROM {{ source('erp', 'gl_entries') }}
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY date_piece, compte, centre_cout ORDER BY _batch_id DESC NULLS LAST) = 1
