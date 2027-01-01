-- Cohérence entre systèmes : un client déclaré perdu par l'événement customer.churned doit être « perdu » dans le CRM.
-- Détecte un CRM qui ne met plus à jour updated_at (changements invisibles pour l'extraction incrémentale).
-- severity: error
-- owner: MKT
WITH ev AS (
  SELECT
    entity_id AS customer_id,
    MIN(occurred_at) AS churned_at
  FROM {{ ref('stg_app__events') }}
  WHERE
    event_type = 'customer.churned'
  GROUP BY
    1
)
SELECT
  ev.customer_id,
  ev.churned_at,
  c.status
FROM ev
LEFT JOIN {{ ref('dim_customer') }} AS c
  ON c.customer_id = ev.customer_id AND c.is_current
WHERE
  c.status IS DISTINCT FROM 'perdu'
