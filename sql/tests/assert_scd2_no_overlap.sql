-- Historisation : les versions d'un même article ne se chevauchent pas et ne laissent pas de trou.
-- severity: error
-- owner: DATA
select sku, version_no, valid_from, valid_to,
       lead(valid_from) over (partition by sku order by version_no) as next_from
from {{ ref('dim_product') }}
qualify next_from is not null and next_from <> valid_to + 1
