-- Délai de première réponse SAV (heures), pour les tickets ayant reçu leur réponse ce jour.
select 'response_hours' as kpi_id, d.date_day, sum(t.response_hours) as numerator,
       count(t.ticket_id)::double as denominator, avg(t.response_hours) as value
from {{ ref('dim_date') }} d left join {{ ref('fact_ticket') }} t on t.answered_date = d.date_day
group by d.date_day
