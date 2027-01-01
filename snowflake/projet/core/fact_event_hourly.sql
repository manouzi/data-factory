-- Volume d'événements applicatifs par heure, type et application (observabilité métier).
SELECT
  DATE_TRUNC('HOUR', occurred_at) AS hour,
  event_type,
  app,
  dept,
  COUNT(*) AS n_events
FROM {{ ref('stg_app__events') }}
GROUP BY ALL
