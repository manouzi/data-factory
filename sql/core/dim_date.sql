-- Calendrier du run : une ligne par jour simulé.
select
    cast(d as date)                                   as date_day,
    cast(datediff('day', cast('{{ var("start_date") }}' as date), cast(d as date)) as integer) as day_index,
    isodow(d)                                         as iso_weekday,      -- 1 = lundi
    isodow(d) = 7                                     as is_sunday,
    weekofyear(d)                                     as iso_week,
    cast(date_trunc('month', d) as date)              as month_start,
    strftime(d, '%Y-%m')                              as year_month,
    ['lundi','mardi','mercredi','jeudi','vendredi','samedi','dimanche'][isodow(d)] as weekday_name
from range(cast('{{ var("start_date") }}' as date), cast('{{ var("end_date") }}' as date), interval 1 day) t(d)
