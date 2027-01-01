-- Écritures analytiques de charges. Ces coûts ne sont observables dans aucune transaction opérationnelle.
select
    strptime(date_piece, '%d/%m/%Y')::date         as entry_date,
    compte                                         as account,
    libelle                                        as label,
    centre_cout                                    as cost_center,
    cast(replace(montant, ',', '.') as double)     as amount,
    _batch_id,
    _source_file
from {{ source('erp', 'gl_entries') }}
qualify row_number() over (partition by date_piece, compte, centre_cout order by _batch_id desc) = 1
