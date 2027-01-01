-- Événements applicatifs : dédoublonnés sur event_id (livraison « au moins une fois »).
select
    event_id,
    cast(cast(occurred_at as timestamptz) as timestamp) as occurred_at,
    type                                                as event_type,
    entity,
    entity_id,
    dept,
    app,
    cause_id,
    payload,
    _batch_id,
    _ingested_at,
    _source_file
from {{ source('app', 'events') }}
qualify row_number() over (partition by event_id order by _batch_id, _source_file) = 1
