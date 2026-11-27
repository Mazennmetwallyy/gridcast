select
    r.period_start_utc,
    timezone('Europe/London', r.period_start_utc::timestamptz) as period_start_local,
    r.region_id,
    r.region_name,
    r.forecast_gco2,
    r.intensity_index,
    m.gas_pct,
    m.nuclear_pct,
    m.wind_pct,
    m.solar_pct,
    m.imports_pct,
    m.renewable_pct
from {{ ref('stg_regional_intensity') }} as r
left join {{ ref('int_regional_mix_wide') }} as m using (period_start_utc, region_id)
where not r.is_aggregate
