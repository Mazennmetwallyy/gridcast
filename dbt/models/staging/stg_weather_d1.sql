-- Hourly weather *forecasts initialised two days earlier* (Open-Meteo previous-runs API).
-- Using two-day-old forecasts instead of observations keeps the model honest: it only
-- sees weather information that was available when a day-ahead forecast is made.
select
    ("time" at time zone 'UTC')::timestamp as hour_utc,
    site,
    wind_speed_100m       as wind_speed_100m_ms,
    shortwave_radiation   as shortwave_radiation_wm2,
    temperature_2m        as temperature_2m_c
from {{ raw('weather_d1') }}
