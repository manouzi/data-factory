-- Cohérence entre systèmes : un client déclaré perdu par l'événement customer.churned doit être « perdu » dans le CRM.
-- Détecte un CRM qui ne met plus à jour updated_at (changements invisibles pour l'extraction incrémentale).
-- severity: error
-- owner: MKT
with ev as (
    select entity_id as customer_id, min(occurred_at) as churned_at
    from {{ ref('stg_app__events') }} where event_type = 'customer.churned' group by 1
)
select ev.customer_id, ev.churned_at, c.status
from ev left join {{ ref('dim_customer') }} c on c.customer_id = ev.customer_id and c.is_current
where c.status is distinct from 'perdu'
