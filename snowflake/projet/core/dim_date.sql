-- Calendrier du run. Écrit à la main pour Snowflake : GENERATOR remplace range(), et les tableaux commencent à 0.
with jours as (
    select dateadd('day', row_number() over (order by seq4()) - 1, '{{ var("start_date") }}'::date) as d
    from table(generator(rowcount => 3660))
)
select
    d                                                 as date_day,
    datediff('day', '{{ var("start_date") }}'::date, d) as day_index,
    dayofweekiso(d)                                   as iso_weekday,      -- 1 = lundi
    dayofweekiso(d) = 7                               as is_sunday,
    weekiso(d)                                        as iso_week,
    date_trunc('month', d)::date                      as month_start,
    to_char(d::date, 'YYYY-MM')                           as year_month,
    decode(dayofweekiso(d), 1, 'lundi', 2, 'mardi', 3, 'mercredi', 4, 'jeudi', 5, 'vendredi', 6, 'samedi', 7, 'dimanche') as weekday_name
from jours
where d < '{{ var("end_date") }}'::date
