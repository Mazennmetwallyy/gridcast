-- One row per national half-hour settlement period.
-- forecast = ESO's final forecast for the period; actual = ESO's estimate after the fact.
select
    (period_start at time zone 'UTC')::timestamp               as period_start_utc,
    (period_start at time zone 'UTC')::timestamp + interval 30 minute as period_end_utc,
    forecast::integer                                           as eso_forecast_gco2,
    actual::integer                                             as actual_gco2,
    intensity_index
from {{ raw('national_intensity') }}
