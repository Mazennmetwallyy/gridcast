-- The API has occasional missing half-hours. Warn (not fail) if any finished
-- month is less than 95% complete, since that would bias monthly averages.
{{ config(severity = 'warn') }}
with months as (
    select
        date_trunc('month', period_start_utc) as month,
        count(*)                              as periods,
        count(*) / (48.0 * extract(day from last_day(date_trunc('month', period_start_utc)))) as completeness
    from {{ ref('stg_national_intensity') }}
    group by 1
)
select *
from months
where completeness < 0.95
  and month < (select date_trunc('month', max(period_start_utc)) from {{ ref('stg_national_intensity') }})
