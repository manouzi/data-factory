select
    code_fournisseur                                    as supplier_id,
    raison_sociale                                      as supplier_name,
    origine                                             as origin,
    cast(replace(delai_jours, ',', '.') as double)      as lead_days,
    cast(replace(fiabilite, ',', '.') as double)        as reliability,
    cast(minimum_commande as integer)                   as moq
from {{ source('erp', 'suppliers') }}
qualify row_number() over (partition by code_fournisseur order by _batch_id desc) = 1
