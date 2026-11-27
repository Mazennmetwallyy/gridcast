select distinct on (region_id)
    region_id,
    region_name,
    dno_region,
    is_aggregate,
    region_name = '{{ var("home_region") }}' as is_home_region
from {{ ref('stg_regional_intensity') }}
order by region_id, period_start_utc desc
