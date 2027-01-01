-- Versions de fiches client observées via l'API. Écrit à la main pour Snowflake : la réponse JSON est une colonne
-- VARIANT, dépliée avec LATERAL FLATTEN au lieu de unnest().
with pages as (
    select p._batch_id, p._ingested_at, p._page, f.value as r
    from {{ source('crm', 'customers') }} p, lateral flatten(input => p.response:data) f
),
versions as (
    select
        r:id::varchar                                         as customer_id,
        r:segment::varchar                                    as segment_id,
        r:zone::varchar                                       as zone_id,
        r:preferred_channel::varchar                          as channel_id,
        r:value_tier::varchar                                 as value_tier,
        r:status::varchar                                     as status,
        convert_timezone('UTC', 'Etc/GMT-1', convert_timezone('UTC', to_timestamp_tz(r:created_at::varchar))::timestamp_ntz) as created_at,
        convert_timezone('UTC', 'Etc/GMT-1', convert_timezone('UTC', to_timestamp_tz(r:churned_at::varchar))::timestamp_ntz) as churned_at,
        r:churn_reason::varchar                               as churn_reason,
        convert_timezone('UTC', 'Etc/GMT-1', convert_timezone('UTC', to_timestamp_tz(r:updated_at::varchar))::timestamp_ntz) as updated_at,
        _batch_id,
        _ingested_at,
        _page
    from pages
)
select * from versions
qualify row_number() over (partition by customer_id, updated_at order by _batch_id) = 1
