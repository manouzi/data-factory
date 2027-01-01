-- Intégrité : toute commande a au moins une ligne.
-- severity: error
-- owner: COM
select order_id from {{ ref('fact_order') }} where n_lines is null or n_lines = 0
