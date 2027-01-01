-- Objectifs mensuels saisis dans Excel : on ne garde que les lignes « mois aaaa »,
-- on convertit les kƒ en ƒ et on écarte la ligne Total.
with cells as (
    select * from {{ source('fin', 'targets') }}
    qualify _batch_id = max(_batch_id) over ()
),
rows as (
    select
        lower(trim(A))                                  as label,
        regexp_extract(lower(trim(A)), '^(\S+)\s+(\d{4})$', 1) as month_name,
        regexp_extract(lower(trim(A)), '^(\S+)\s+(\d{4})$', 2) as year_txt,
        B, C, D, E, F, excel_row, _source_file
    from cells
)
select
    make_date(cast(r.year_txt as integer), m.month_num, 1) as month_start,
    cast(r.B as double) * 1000                             as revenue_target,      -- saisi en kƒ
    cast(r.C as double)                                    as orders_target,
    cast(r.D as double)                                    as otd_target,
    cast(r.E as double)                                    as op_margin_target,
    cast(r.F as double)                                    as stock_days_max,
    r.excel_row,
    r._source_file
from rows r
join {{ ref('map_months_fr') }} m on m.month_name = r.month_name
where r.year_txt <> ''
