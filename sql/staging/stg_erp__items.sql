-- Instantanés quotidiens du référentiel articles, typés (virgule décimale, dates jj/mm/aaaa).
-- Une ligne = un article tel que publié un soir donné : c'est la matière première de la SCD2.
select
    strptime(regexp_extract(_source_file, '(\d{8})', 1), '%Y%m%d')::date as snapshot_date,
    code_article                                   as sku,
    libelle                                        as product_name,
    famille                                        as category_id,
    fournisseur                                    as supplier_id,
    cast(replace(prix_vente, ',', '.') as double)  as list_price,
    cast(replace(prix_achat, ',', '.') as double)  as unit_cost,
    cast(replace(poids_kg, ',', '.') as double)    as weight_kg,
    classe_abc                                     as abc_class,
    strptime(date_creation, '%d/%m/%Y')::date      as created_date,
    strptime(date_modif, '%d/%m/%Y')::date         as modified_date,
    _batch_id,
    _source_file,
    _source_row
from {{ source('erp', 'items') }}
qualify row_number() over (partition by code_article, snapshot_date order by _batch_id desc) = 1
