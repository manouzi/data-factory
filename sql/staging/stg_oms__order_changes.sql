-- Journal CDC des commandes, typé. Une ligne = un changement d'état validé dans l'OMS.
-- Dédoublonnage sur le LSN : un lot rejoué (reprise) ne crée pas de doublon.
select
    lsn,
    cast(commit_ts as timestamp)          as changed_at,
    op,
    order_id,
    status,
    warehouse_id,
    shipment_ref,
    customer_ref                          as customer_id,
    channel,
    zone,
    total_cents / 100.0                   as order_value,     -- l'OMS stocke des centimes
    discount_pct / 100.0                  as discount_rate,
    campaign_id,
    cast(promised_date as date)           as promised_date,
    _batch_id,
    _ingested_at,
    _source_file,
    _source_row
from {{ source('oms', 'cdc_orders') }}
qualify row_number() over (partition by lsn order by _batch_id) = 1
