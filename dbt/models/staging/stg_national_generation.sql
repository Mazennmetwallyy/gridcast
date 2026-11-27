select
    (period_start at time zone 'UTC')::timestamp as period_start_utc,
    fuel,
    perc::double                                 as share_pct
from {{ raw('national_generation') }}
