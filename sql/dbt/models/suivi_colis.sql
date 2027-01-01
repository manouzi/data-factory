{{ config(materialized='incremental', unique_key='tracking_no', incremental_strategy='delete+insert', schema='incremental') }}
-- Suivi des colis, mis à jour nuit après nuit sans tout recalculer.
--
-- Le transporteur envoie des scans en retard : un colis livré lundi peut n'apparaître que dans le fichier de mercredi.
-- Filtrer sur la date du scan (event_time > dernière date connue) les perdrait pour toujours. On se repère donc sur le
-- LOT de chargement : tout colis cité dans un lot nouveau est recalculé avec l'ensemble de ses scans, puis remplacé.
with scans as (
    select * from {{ source('tms', 'tracking_events') }}
    where _batch_id <= {{ var('lot_max', 2147483647) }}      -- rejoue une nuit donnée ; sans effet par défaut
),
colis_a_recalculer as (
    select distinct tracking_no from scans
    {% if is_incremental() %}
    where _batch_id > (select coalesce(max(dernier_lot), -1) from {{ this }})
    {% endif %}
),
typed as (
    select
        s.tracking_no,
        'CMD-' || substr(s.order_ref, 4)                as order_id,
        s.depot                                         as warehouse_id,
        s.event,
        strptime(s.event_time, '%Y-%m-%dT%H:%M')        as event_at,
        cast(s.nb_colis as integer)                     as parcels,
        cast(s.billed_amount as double)                 as billed_amount,
        s._batch_id
    from scans s
    join colis_a_recalculer c on c.tracking_no = s.tracking_no
    qualify row_number() over (partition by s.tracking_no, s.event, s.event_time order by s._batch_id) = 1
)
select
    tracking_no,
    any_value(order_id)                                 as order_id,
    any_value(warehouse_id)                             as warehouse_id,
    min(event_at) filter (where event = 'PICKUP')       as picked_up_at,
    max(event_at) filter (where event = 'DELIVERED')    as delivered_at,
    count(*) filter (where event = 'FAILED')            as failed_attempts,
    sum(parcels) filter (where event = 'PICKUP')        as parcels,
    sum(billed_amount) filter (where event = 'PICKUP')  as billed_amount,
    max(_batch_id)                                      as dernier_lot
from typed
group by tracking_no
