select
    period_start_utc,
    region_id,
    sum(share_pct) filter (where fuel = 'gas')     as gas_pct,
    sum(share_pct) filter (where fuel = 'nuclear') as nuclear_pct,
    sum(share_pct) filter (where fuel = 'wind')    as wind_pct,
    sum(share_pct) filter (where fuel = 'solar')   as solar_pct,
    sum(share_pct) filter (where fuel = 'imports') as imports_pct,
    sum(share_pct) filter (where fuel in ('wind', 'solar', 'hydro')) as renewable_pct
from {{ ref('stg_regional_generation') }}
group by period_start_utc, region_id
