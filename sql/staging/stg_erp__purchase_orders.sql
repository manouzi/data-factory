-- Commandes d'achat : l'export quotidien ne contient que les commandes modifiées ; on garde le dernier état.
select
    num_commande                                         as po_id,
    fournisseur                                          as supplier_id,
    site                                                 as warehouse_id,
    strptime(date_envoi, '%d/%m/%Y %H:%M')               as sent_at,
    strptime(date_prevue, '%d/%m/%Y %H:%M')              as expected_at,
    strptime(date_arrivee, '%d/%m/%Y %H:%M')             as arrived_at,
    strptime(date_reception, '%d/%m/%Y %H:%M')           as received_at,
    statut                                               as status,
    cast(unites as integer)                              as units,
    cast(replace(delai_jours, ',', '.') as double)       as lead_days,
    motif_retard                                         as delay_reason,
    strptime(regexp_extract(_source_file, '(\d{8})', 1), '%Y%m%d')::date as export_date,
    _batch_id,
    _source_file
from {{ source('erp', 'purchase_orders') }}
qualify row_number() over (partition by num_commande order by export_date desc, _batch_id desc) = 1
