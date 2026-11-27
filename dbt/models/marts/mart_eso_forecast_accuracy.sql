-- How good is the ESO's own (final, short-horizon) forecast, by month and local hour?
select
    date_trunc('month', date_local)::date      as month,
    floor(hour_local)::int                     as hour_local,
    count(*)                                   as periods,
    round(avg(abs(eso_error_gco2)), 2)         as mae_gco2,
    round(avg(eso_error_gco2), 2)              as bias_gco2,
    round(sqrt(avg(eso_error_gco2 ^ 2)), 2)    as rmse_gco2
from {{ ref('fct_national_halfhour') }}
where actual_gco2 is not null
group by 1, 2
