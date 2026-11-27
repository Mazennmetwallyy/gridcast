-- For each day in the home region, the cleanest and dirtiest 3-hour windows
-- (six consecutive half-hours), and how much CO2 shifting a 3-hour, 7 kW EV charge
-- from the dirtiest to the cleanest window would save.
with home as (
    select f.*
    from {{ ref('fct_regional_halfhour') }} as f
    join {{ ref('dim_region') }} as d using (region_id)
    where d.is_home_region
),

rolling as (
    select
        period_start_local::date as date_local,
        period_start_local       as window_start_local,
        avg(forecast_gco2) over (
            partition by period_start_local::date
            order by period_start_utc rows between current row and 5 following
        )                        as window_avg_gco2,
        count(*) over (
            partition by period_start_local::date
            order by period_start_utc rows between current row and 5 following
        )                        as window_periods
    from home
),

ranked as (
    select
        *,
        row_number() over (partition by date_local order by window_avg_gco2 asc)  as rank_clean,
        row_number() over (partition by date_local order by window_avg_gco2 desc) as rank_dirty
    from rolling
    where window_periods = 6
)

select
    c.date_local,
    c.window_start_local                    as cleanest_start_local,
    round(c.window_avg_gco2, 1)             as cleanest_avg_gco2,
    d.window_start_local                    as dirtiest_start_local,
    round(d.window_avg_gco2, 1)             as dirtiest_avg_gco2,
    -- 7 kW for 3 hours = 21 kWh; g/kWh * kWh / 1000 = kg
    round((d.window_avg_gco2 - c.window_avg_gco2) * 21 / 1000, 2) as ev_charge_saving_kg
from ranked as c
join ranked as d on d.date_local = c.date_local and d.rank_dirty = 1
where c.rank_clean = 1
