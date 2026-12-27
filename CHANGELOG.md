# Changelog

## Unreleased

### Upgrading

- Run `flexmeasures weather update-sensors` once (try it with `--dry-run` first), ideally right before or after upgrading to FlexMeasures v1.3.0. From that version on, forecasts with a finer resolution than the weather hold each hourly value for the hour, unless the weather sensor has the attributes this command sets. Sensors on which you set `interpolate` or `cell-method` yourself are left alone.

### Changes

- Clarify asset selection during weather sensor registration.
- Warn about matching sensors at the same location and save forecasts to the one on a weather station, or else to the sensor with the lowest ID.
- Mark registered weather sensors with a `weather_sensor` attribute, and only save forecasts to sensors on other asset types when they have it.
- Keep the API key out of the error of a weather request that cannot be sent, and call both weather APIs over HTTPS.
- Support pandas 3, by locking the requirements to FlexMeasures v1.2.0 (the first FlexMeasures version to support it) [see PR #27](https://github.com/FlexMeasures/flexmeasures-weather/pull/27).
- Let new weather sensors say how their signal moves between hourly values, with the attributes `interpolate` and `cell-method`, so that FlexMeasures (from v1.3.0) forecasts with a signal that moves gradually, rather than one that jumps every hour. The new command `flexmeasures weather update-sensors` sets them on existing sensors.
