-- Dimension client historisée (SCD2) à partir des versions observées dans le CRM.
-- Attributs suivis : segment, zone, canal préféré, palier de valeur, statut.
with v as (
    select *,
        md5(concat_ws('|', segment_id, zone_id, channel_id, value_tier, status)) as attr_hash
    from {{ ref('stg_crm__customers') }}
),
flagged as (
    select *,
        case when lag(attr_hash) over (partition by customer_id order by updated_at) is distinct from attr_hash
             then 1 else 0 end as is_change
    from v
),
islands as (
    select *, sum(is_change) over (partition by customer_id order by updated_at) as version_no from flagged
),
versions as (
    select customer_id, version_no,
        min(updated_at) as valid_from_ts,
        arg_min(segment_id, updated_at) as segment_id, arg_min(zone_id, updated_at) as zone_id,
        arg_min(channel_id, updated_at) as channel_id, arg_min(value_tier, updated_at) as value_tier,
        arg_min(status, updated_at) as status,
        max(created_at) as created_at, max(churned_at) as churned_at, max(churn_reason) as churn_reason
    from islands group by customer_id, version_no
)
select
    customer_id || '#' || version_no                           as customer_sk,
    customer_id, version_no, segment_id, zone_id, channel_id, value_tier, status,
    created_at,
    max(churned_at) over (partition by customer_id)            as churned_at,
    max(churn_reason) over (partition by customer_id)          as churn_reason,
    valid_from_ts                                              as valid_from,
    coalesce(lead(valid_from_ts) over (partition by customer_id order by version_no), timestamp '9999-12-31') as valid_to,
    lead(valid_from_ts) over (partition by customer_id order by version_no) is null as is_current
from versions
