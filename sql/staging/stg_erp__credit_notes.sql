-- Avoirs : remboursements intégraux, remboursements de retour, gestes commerciaux.
select
    num_avoir                                      as refund_id,
    commande                                       as order_id,
    strptime(date_avoir, '%d/%m/%Y %H:%M')         as refunded_at,
    cast(replace(montant, ',', '.') as double)     as amount,
    motif                                          as reason,
    _batch_id,
    _source_file,
    _source_row
from {{ source('erp', 'credit_notes') }}
qualify row_number() over (partition by num_avoir order by _batch_id) = 1
