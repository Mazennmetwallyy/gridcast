-- Pivot the long generation mix into one row per half-hour.
select
    period_start_utc,
    sum(share_pct) filter (where fuel = 'gas')      as gas_pct,
    sum(share_pct) filter (where fuel = 'coal')     as coal_pct,
    sum(share_pct) filter (where fuel = 'nuclear')  as nuclear_pct,
    sum(share_pct) filter (where fuel = 'wind')     as wind_pct,
    sum(share_pct) filter (where fuel = 'solar')    as solar_pct,
    sum(share_pct) filter (where fuel = 'hydro')    as hydro_pct,
    sum(share_pct) filter (where fuel = 'biomass')  as biomass_pct,
    sum(share_pct) filter (where fuel = 'imports')  as imports_pct,
    sum(share_pct) filter (where fuel = 'other')    as other_pct,
    sum(share_pct) filter (where fuel in ('wind', 'solar', 'hydro')) as renewable_pct,
    sum(share_pct) filter (where fuel in ('gas', 'coal'))            as fossil_pct,
    sum(share_pct)                                                   as total_pct
from {{ ref('stg_national_generation') }}
group by period_start_utc
