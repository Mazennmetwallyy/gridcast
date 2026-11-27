-- Regions 1-14 are the distribution network areas; 15-18 are England, Scotland,
-- Wales and GB aggregates, which are flagged so marts can drop them.
select
    (period_start at time zone 'UTC')::timestamp as period_start_utc,
    region_id::integer                           as region_id,
    region                                       as region_name,
    dno_region,
    region_id > 14                               as is_aggregate,
    forecast::integer                            as forecast_gco2,
    intensity_index
from {{ raw('regional_intensity') }}
