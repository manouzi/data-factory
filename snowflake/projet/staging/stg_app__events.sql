-- Événements applicatifs : dédoublonnés sur event_id (livraison « au moins une fois »).
SELECT
  event_id,
  CONVERT_TIMEZONE(
    'UTC',
    'Etc/GMT-1',
    CAST(CONVERT_TIMEZONE('UTC', TO_TIMESTAMP_TZ(occurred_at)) AS TIMESTAMPNTZ)
  ) AS occurred_at,
  type AS event_type,
  entity,
  entity_id,
  dept,
  app,
  cause_id,
  payload,
  _batch_id,
  _ingested_at,
  _source_file
FROM {{ source('app', 'events') }}
QUALIFY
  ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY _batch_id, _source_file) = 1
