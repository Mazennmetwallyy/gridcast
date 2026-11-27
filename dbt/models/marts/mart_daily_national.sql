select
    date_local,
    count(*)                         as periods,
    round(avg(actual_gco2), 1)       as avg_gco2,
    min(actual_gco2)                 as min_gco2,
    max(actual_gco2)                 as max_gco2,
    round(avg(renewable_pct), 1)     as renewable_pct,
    round(avg(wind_pct), 1)          as wind_pct,
    round(avg(solar_pct), 1)         as solar_pct,
    round(avg(gas_pct), 1)           as gas_pct,
    round(avg(abs(eso_error_gco2)), 1) as eso_mae_gco2
from {{ ref('fct_national_halfhour') }}
where actual_gco2 is not null
group by date_local
