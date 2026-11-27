-- The generation mix of each period should add up to ~100%. The API rounds each
-- fuel to one decimal place, so allow a small tolerance.
{{ config(severity = 'error') }}
select period_start_utc, total_pct
from {{ ref('int_national_mix_wide') }}
where abs(total_pct - 100) > 1.5
