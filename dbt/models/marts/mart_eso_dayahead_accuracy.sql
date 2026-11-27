-- Honest day-ahead accuracy of the ESO forecast, from our own archive of its
-- forecasts: error of the forecast issued 12-36 hours before each period.
with joined as (
    select
        s.issued_at_utc,
        s.period_start_utc,
        date_diff('minute', s.issued_at_utc, s.period_start_utc) / 60.0 as lead_hours,
        s.eso_forecast_gco2,
        f.actual_gco2
    from {{ ref('stg_eso_forecast_snapshots') }} as s
    join {{ ref('fct_national_halfhour') }} as f using (period_start_utc)
    where f.actual_gco2 is not null
)

select
    floor(lead_hours / 6) * 6         as lead_bucket_hours,
    count(*)                          as periods,
    round(avg(abs(eso_forecast_gco2 - actual_gco2)), 2) as mae_gco2,
    round(avg(eso_forecast_gco2 - actual_gco2), 2)      as bias_gco2
from joined
where lead_hours >= 0
group by 1
order by 1
