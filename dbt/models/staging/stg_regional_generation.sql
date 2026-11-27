select
    (period_start at time zone 'UTC')::timestamp as period_start_utc,
    region_id::integer                           as region_id,
    fuel,
    perc::double                                 as share_pct
from {{ raw('regional_generation') }}
