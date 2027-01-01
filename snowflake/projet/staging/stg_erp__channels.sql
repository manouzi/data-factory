SELECT
  code_canal AS channel_id,
  libelle AS channel_name,
  CAST(REPLACE(taux_commission, ',', '.') AS DOUBLE) AS commission_rate,
  CAST(delai_promis_jours AS INT) AS promise_days
FROM {{ source('erp', 'channels') }}
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY code_canal ORDER BY _batch_id DESC NULLS LAST) = 1
