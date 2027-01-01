-- Dimension produit historisée (SCD de type 2).
-- Méthode « îlots » : on compare chaque instantané au précédent ; un changement d'un attribut suivi
-- ouvre une nouvelle version. valid_from de la 1re version = date de création de l'article dans l'ERP.
with snap as (
    select *,
        md5(concat_ws('|', product_name, category_id, supplier_id, list_price, unit_cost, weight_kg, abc_class)) as attr_hash
    from {{ ref('stg_erp__items') }}
),
flagged as (
    select *,
        case when lag(attr_hash) over (partition by sku order by snapshot_date) is distinct from attr_hash
             then 1 else 0 end as is_change
    from snap
),
islands as (
    select *, sum(is_change) over (partition by sku order by snapshot_date) as version_no
    from flagged
),
versions as (
    select
        sku, version_no,
        min(snapshot_date)      as first_seen,
        any_value(product_name) as product_name,
        any_value(category_id)  as category_id,
        any_value(supplier_id)  as supplier_id,
        any_value(list_price)   as list_price,
        any_value(unit_cost)    as unit_cost,
        any_value(weight_kg)    as weight_kg,
        any_value(abc_class)    as abc_class,
        min(created_date)       as created_date,
        any_value(attr_hash)    as attr_hash
    from islands
    group by sku, version_no
)
select
    sku || '#' || version_no                                           as product_sk,
    sku,
    version_no,
    product_name, category_id, supplier_id, list_price, unit_cost, weight_kg, abc_class,
    case when version_no = 1 then created_date else first_seen end     as valid_from,
    coalesce(lead(first_seen) over (partition by sku order by version_no) - 1, date '9999-12-31') as valid_to,
    lead(first_seen) over (partition by sku order by version_no) is null as is_current,
    attr_hash
from versions
