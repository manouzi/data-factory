select
    num_commande              as po_id,
    cast(ligne as integer)    as line_no,
    code_article              as sku,
    cast(quantite as integer) as qty
from {{ source('erp', 'po_lines') }}
qualify row_number() over (partition by num_commande, ligne order by _batch_id desc) = 1
