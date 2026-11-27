-- Weather features from each archived live forecast run (for live predictions).
{{ weather_features(ref('stg_weather_live'), keys=['issued_at_utc']) }}
