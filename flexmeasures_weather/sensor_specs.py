from datetime import timedelta

"""
This maps sensor specs which we can use in FlexMeasures to Weather labels.
Note: Sensor names we use in FM need to be unique per weather station.
At the moment, we only extract from Weather hourly data.
"""


weather_attributes = {
    "daily_seasonality": True,
    "weekly_seasonality": False,
    "yearly_seasonality": True,
}


mapping = [
    dict(
        fm_sensor_name="temperature",
        OWM_sensor_name="temp",
        WAPI_sensor_name="temp_c",
        unit="°C",
        event_resolution=timedelta(minutes=60),
        attributes=weather_attributes,
    ),
    dict(
        fm_sensor_name="wind speed",
        OWM_sensor_name="wind_speed",
        WAPI_sensor_name="wind_kph",
        unit="m/s",
        event_resolution=timedelta(minutes=60),
        attributes=weather_attributes,
    ),
    dict(
        fm_sensor_name="cloud cover",
        OWM_sensor_name="clouds",
        WAPI_sensor_name="cloud",
        unit="%",
        event_resolution=timedelta(minutes=60),
        attributes=weather_attributes,
    ),
    dict(
        fm_sensor_name="irradiance",  # in save_forecasts_to_db, we catch this name and do the actual computation to get to the irradiance
        OWM_sensor_name="clouds",
        WAPI_sensor_name="cloud",
        unit="W/m²",
        event_resolution=timedelta(minutes=60),
        attributes=weather_attributes,
    ),
]


# Sensors whose hourly values stand for a moment (the start of the hour), per weather provider, as far as we could establish.
# Irradiance is a moment for each provider, as we compute it for the start of the hour ourselves.
# WeatherAPI describes its hourly values as snapshots at the top of the hour, which its temperatures at airports agree with,
# but for wind speed its documentation contradicts itself: a maximum, or a 10-minute average.
# OpenWeatherMap does not say what its hourly values stand for.
sensors_with_values_for_a_moment = {
    "OWM": ("irradiance",),
    "WAPI": ("temperature", "cloud cover", "irradiance"),
}


def get_interpolation_attributes(sensor_name: str, provider: str) -> dict[str, str]:
    """Get the attributes that let FlexMeasures (from v1.3.0) forecast with a smooth signal, rather than one that jumps every hour.

    Values for a moment are joined by straight lines.
    Other values count as hourly averages (the default of ``cell-method``), and get a curve that preserves them.
    """
    if sensor_name in sensors_with_values_for_a_moment.get(provider, ()):
        return {"cell-method": "point", "interpolate": "linear"}
    return {"interpolate": "monotone"}
