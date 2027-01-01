-- Lignes de commande : prix convertis de centimes en florins, dernière version par ligne.
select
    order_id,
    line_no,
    sku,
    qty,
    unit_price_cents / 100.0     as unit_price,
    cast(commit_ts as timestamp) as created_at,
    lsn,
    _batch_id,
    _source_file,
    _source_row
from {{ source('oms', 'cdc_order_lines') }}
qualify row_number() over (partition by order_id, line_no order by lsn desc, _batch_id desc) = 1
