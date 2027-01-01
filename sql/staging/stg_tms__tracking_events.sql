-- Scans du transporteur. Sa référence de commande n'a pas de tiret : CMD0000123 → CMD-0000123.
select
    tracking_no,
    'CMD-' || substr(order_ref, 4)                         as order_id,
    depot                                                  as warehouse_id,
    event,
    strptime(event_time, '%Y-%m-%dT%H:%M')                 as event_at,
    cast(weight_kg as double)                              as weight_kg,
    cast(nb_colis as integer)                              as parcels,
    cast(billed_amount as double)                          as billed_amount,
    strptime(regexp_extract(_source_file, '(\d{8})', 1), '%Y%m%d')::date as file_date,
    _batch_id,
    _source_file,
    _source_row
from {{ source('tms', 'tracking_events') }}
qualify row_number() over (partition by tracking_no, event, event_time order by _batch_id) = 1
