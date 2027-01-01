-- Tickets : chaque export quotidien redonne les tickets modifiés ; on garde la version la plus récente.
select
    "N° ticket"                                      as ticket_id,
    "Commande"                                       as order_id,
    "Client"                                         as customer_id,
    "Motif"                                          as reason,
    strptime("Créé le", '%d/%m/%Y %H:%M')            as created_at,
    strptime("Répondu le", '%d/%m/%Y %H:%M')         as answered_at,
    strptime("Résolu le", '%d/%m/%Y %H:%M')          as resolved_at,
    "Issue"                                          as outcome,
    "Statut"                                         as status,
    strptime(regexp_extract(_source_file, '(\d{8})', 1), '%Y%m%d')::date as export_date,
    _batch_id,
    _source_file,
    _source_row
from {{ source('hdk', 'tickets') }}
qualify row_number() over (partition by "N° ticket" order by export_date desc, _batch_id desc) = 1
