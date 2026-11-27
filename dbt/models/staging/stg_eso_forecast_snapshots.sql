-- The ESO's 48-hour-ahead national forecast, archived by the daily job.
-- The public API only keeps the final forecast for past periods, so this archive
-- is the only way to measure how good the ESO's *day-ahead* forecast really is.
select
    (issued_at at time zone 'UTC')::timestamp    as issued_at_utc,
    (period_start at time zone 'UTC')::timestamp as period_start_utc,
    forecast::integer                            as eso_forecast_gco2
from {{ raw('eso_forecast_snapshots') }}
