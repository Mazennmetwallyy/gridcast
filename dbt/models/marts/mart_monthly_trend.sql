-- Month-level trend with a year-on-year comparison.
with monthly as (
    select
        date_trunc('month', date_local)::date as month,
        round(avg(actual_gco2), 1)            as avg_gco2,
        round(avg(renewable_pct), 1)          as renewable_pct,
        round(avg(wind_pct), 1)               as wind_pct,
        round(avg(solar_pct), 1)              as solar_pct,
        round(avg(gas_pct), 1)                as gas_pct,
        round(avg(coal_pct), 2)               as coal_pct,
        round(avg(nuclear_pct), 1)            as nuclear_pct,
        round(avg(imports_pct), 1)            as imports_pct,
        round(100.0 * avg((intensity_index in ('very low', 'low'))::int), 1) as pct_low_periods,
        count(*)                              as periods
    from {{ ref('fct_national_halfhour') }}
    where actual_gco2 is not null
    group by 1
)

select
    m.*,
    p.avg_gco2                                        as avg_gco2_prev_year,
    round(100.0 * (m.avg_gco2 - p.avg_gco2) / p.avg_gco2, 1) as yoy_change_pct
from monthly as m
left join monthly as p on p.month = m.month - interval 1 year
order by m.month
