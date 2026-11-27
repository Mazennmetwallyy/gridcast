-- Live weather forecasts archived by the daily job, stamped with their issue time.
select
    (issued_at at time zone 'UTC')::timestamp as issued_at_utc,
    ("time" at time zone 'UTC')::timestamp    as hour_utc,
    site,
    wind_speed_100m       as wind_speed_100m_ms,
    shortwave_radiation   as shortwave_radiation_wm2,
    temperature_2m        as temperature_2m_c
from {{ raw('weather_live') }}
