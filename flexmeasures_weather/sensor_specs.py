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

# These attributes let FlexMeasures (from v1.3.0) forecast with a signal that moves gradually between its hourly values,
# rather than one that jumps every hour.
# They are the same for each weather provider, so sensors can be reused after switching providers.
# If the values of a provider turn out to stand for something else, they need sensors of their own.
interpolation_attributes = ("cell-method", "interpolate")

# Values for a moment (the start of the hour) are joined by straight lines.
# We compute irradiance for that moment ourselves, and take cloud cover to be for that moment, too.
# For temperature, comparing the values with measurements at airports is in line with a moment.
moment_attributes = {"cell-method": "point", "interpolate": "linear"}

# What the wind speeds stand for is unclear, so they count as hourly averages (the default of ``cell-method``),
# and get a curve that preserves them.
average_attributes = {"interpolate": "monotone"}


mapping = [
    dict(
        fm_sensor_name="temperature",
        OWM_sensor_name="temp",
        WAPI_sensor_name="temp_c",
        unit="°C",
        event_resolution=timedelta(minutes=60),
        attributes={**weather_attributes, **moment_attributes},
    ),
    dict(
        fm_sensor_name="wind speed",
        OWM_sensor_name="wind_speed",
        WAPI_sensor_name="wind_kph",
        unit="m/s",
        event_resolution=timedelta(minutes=60),
        attributes={**weather_attributes, **average_attributes},
    ),
    dict(
        fm_sensor_name="cloud cover",
        OWM_sensor_name="clouds",
        WAPI_sensor_name="cloud",
        unit="%",
        event_resolution=timedelta(minutes=60),
        attributes={**weather_attributes, **moment_attributes},
    ),
    dict(
        fm_sensor_name="irradiance",  # in save_forecasts_to_db, we catch this name and do the actual computation to get to the irradiance
        OWM_sensor_name="clouds",
        WAPI_sensor_name="cloud",
        unit="W/m²",
        event_resolution=timedelta(minutes=60),
        attributes={**weather_attributes, **moment_attributes},
    ),
]
