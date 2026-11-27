-- Typical intensity by region, season and local hour over the last 12 months:
-- "when is the grid cleanest where I live?"
with recent as (
    select *
    from {{ ref('fct_regional_halfhour') }}
    where period_start_utc >= (select max(period_start_utc) from {{ ref('fct_regional_halfhour') }})
                              - interval 365 day
)

select
    region_id,
    region_name,
    case
        when month(period_start_local) in (12, 1, 2) then 'winter'
        when month(period_start_local) in (3, 4, 5) then 'spring'
        when month(period_start_local) in (6, 7, 8) then 'summer'
        else 'autumn'
    end                                  as season,
    hour(period_start_local)             as hour_local,
    round(avg(forecast_gco2), 1)         as avg_gco2,
    round(avg(renewable_pct), 1)         as renewable_pct,
    count(*)                             as periods
from recent
group by all
