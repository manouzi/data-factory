-- Versions de fiches client observées via l'API (UTC → heure d'Ilvane par la session DuckDB).
-- Une ligne = une version vue par un appel ; deux changements entre deux appels n'en font qu'une.
with pages as (
    select _batch_id, _ingested_at, _page, unnest(response.data) as r
    from {{ source('crm', 'customers') }}
)
select
    r.id                                                  as customer_id,
    r.segment                                             as segment_id,
    r.zone                                                as zone_id,
    r.preferred_channel                                   as channel_id,
    r.value_tier,
    r.status,
    cast(cast(r.created_at as timestamptz) as timestamp)  as created_at,
    cast(cast(r.churned_at as timestamptz) as timestamp)  as churned_at,
    r.churn_reason,
    cast(cast(r.updated_at as timestamptz) as timestamp)  as updated_at,
    _batch_id,
    _ingested_at,
    _page
from pages
qualify row_number() over (partition by r.id, r.updated_at order by _batch_id) = 1
