# Changelog

## Unreleased

- Clarify asset selection during weather sensor registration.
- Warn about matching sensors at the same location and save forecasts to the one on a weather station, or else to the sensor with the lowest ID.
- Mark registered weather sensors with a `weather_sensor` attribute, and only save forecasts to sensors on other asset types when they have it.
- Keep the API key out of the error of a weather request that cannot be sent, and call both weather APIs over HTTPS.
- Support pandas 3, by locking the requirements to FlexMeasures v1.2.0 (the first FlexMeasures version to support it) [see PR #27](https://github.com/FlexMeasures/flexmeasures-weather/pull/27).
- Let weather sensors say how their signal moves between hourly values, by setting the `interpolate` attribute (and `cell-method`, for values that stand for a moment) on the next import of forecasts, so that FlexMeasures (from v1.3.0) forecasts with a smooth signal rather than one that jumps every hour. Sensors that have either attribute already are left alone.
