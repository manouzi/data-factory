-- Scores de satisfaction publiés par le calcul de fin de période du CRM.
with pages as (
    select _batch_id, unnest(response.data) as r from {{ source('crm', 'satisfaction') }}
)
select
    r.customer_id,
    r.score,
    cast(cast(r.computed_at as timestamptz) as timestamp) as computed_at,
    _batch_id
from pages
qualify row_number() over (partition by r.customer_id, r.computed_at order by _batch_id) = 1
