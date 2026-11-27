-- The core fact table: one row per national half-hour with intensity, the ESO's
-- forecast error, generation mix, day-ahead weather and local-time calendar fields.
with base as (
    select
        i.period_start_utc,
        timezone('Europe/London', i.period_start_utc::timestamptz) as period_start_local,
        i.actual_gco2,
        i.eso_forecast_gco2,
        i.eso_forecast_gco2 - i.actual_gco2 as eso_error_gco2,
        i.intensity_index,
        m.* exclude (period_start_utc, total_pct),
        w.* exclude (period_start_utc)
    from {{ ref('stg_national_intensity') }} as i
    left join {{ ref('int_national_mix_wide') }} as m using (period_start_utc)
    left join {{ ref('int_weather_halfhour') }} as w using (period_start_utc)
)

select
    *,
    period_start_local::date                       as date_local,
    hour(period_start_local) + minute(period_start_local) / 60.0 as hour_local,
    isodow(period_start_local)                     as iso_dow,
    isodow(period_start_local) >= 6                as is_weekend,
    month(period_start_local)                      as month_num,
    case
        when month(period_start_local) in (12, 1, 2) then 'winter'
        when month(period_start_local) in (3, 4, 5) then 'spring'
        when month(period_start_local) in (6, 7, 8) then 'summer'
        else 'autumn'
    end                                            as season
from base
