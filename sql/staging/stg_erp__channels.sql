select
    code_canal                                          as channel_id,
    libelle                                             as channel_name,
    cast(replace(taux_commission, ',', '.') as double)  as commission_rate,
    cast(delai_promis_jours as integer)                 as promise_days
from {{ source('erp', 'channels') }}
qualify row_number() over (partition by code_canal order by _batch_id desc) = 1
