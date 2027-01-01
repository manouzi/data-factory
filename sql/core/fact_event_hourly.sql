-- Volume d'événements applicatifs par heure, type et application (observabilité métier).
select date_trunc('hour', occurred_at) as hour, event_type, app, dept, count(*) as n_events
from {{ ref('stg_app__events') }}
group by all
