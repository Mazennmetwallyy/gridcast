{#
  Collapse site-level hourly weather into grid-relevant features and map each hourly
  value onto the two half-hour periods it covers. Shared by the historical (day-ahead)
  and live forecast weather so the model sees identical features in backtest and live.
  Wind power scales roughly with the cube of wind speed until turbines reach rated
  output (~13 m/s), so a clipped cube is a cheap physical feature.
#}
{% macro weather_features(relation, keys=[]) %}
{%- set k = keys | join(', ') ~ (', ' if keys else '') -%}
with hourly as (
    select
        {{ k }}hour_utc,
        avg(wind_speed_100m_ms) filter (
            where site in ('dogger_bank', 'hornsea', 'east_anglia_offshore', 'irish_sea', 'moray_firth')
        ) as wind_offshore_ms,
        avg(wind_speed_100m_ms) filter (where site in ('central_scotland', 'moray_firth'))
            as wind_scotland_ms,
        avg(least(wind_speed_100m_ms, 13) ^ 3) filter (
            where site in ('dogger_bank', 'hornsea', 'east_anglia_offshore', 'irish_sea',
                           'moray_firth', 'central_scotland')
        ) as wind_power_proxy,
        avg(shortwave_radiation_wm2) filter (
            where site in ('oxford', 'london', 'birmingham', 'manchester')
        ) as solar_wm2,
        avg(temperature_2m_c) filter (
            where site in ('oxford', 'london', 'birmingham', 'manchester')
        ) as temperature_c
    from {{ relation }}
    group by all
)

select {{ k }}hour_utc as period_start_utc, * exclude ({{ k }}hour_utc) from hourly
union all
select {{ k }}hour_utc + interval 30 minute, * exclude ({{ k }}hour_utc) from hourly
{% endmacro %}
