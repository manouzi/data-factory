-- Scores de satisfaction. Écrit à la main pour Snowflake (VARIANT et LATERAL FLATTEN).
with pages as (
    select p._batch_id, f.value as r
    from {{ source('crm', 'satisfaction') }} p, lateral flatten(input => p.response:data) f
),
scores as (
    select
        r:customer_id::varchar                                as customer_id,
        r:score::double                                       as score,
        convert_timezone('UTC', 'Etc/GMT-1', convert_timezone('UTC', to_timestamp_tz(r:computed_at::varchar))::timestamp_ntz) as computed_at,
        _batch_id
    from pages
)
select * from scores
qualify row_number() over (partition by customer_id, computed_at order by _batch_id) = 1
