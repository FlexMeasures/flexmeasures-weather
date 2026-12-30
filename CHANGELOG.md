# Changelog

## v0.1.0 | December 30, 2026

This is the first release of this plugin. It imports hourly weather forecasts into FlexMeasures (v1.1.0 or higher), for temperature, wind speed, cloud cover and irradiance.

### Upgrading

These steps are for those who already used this plugin before it had releases.

- The plugin looks for a nearby weather station within 0.3 degrees of latitude and longitude by default, which used to be 1 degree. To keep using a station further away, set `WEATHER_MAXIMAL_DEGREE_LOCATION_DISTANCE` [see PR #22](https://github.com/FlexMeasures/flexmeasures-weather/pull/22).
- Run `flexmeasures weather update-sensors` once, when upgrading to FlexMeasures v1.3.0. From that version on, forecasts with a finer resolution than the weather hold each hourly value for the hour, until you update your weather sensors. The command gives existing sensors for temperature, cloud cover and irradiance a resolution of zero, which takes a backup to undo, so read [Updating existing sensors](README.md#usage) first.

### Changes

- Support two weather providers, OpenWeatherMap and Weather API: choose one with the setting `WEATHER_PROVIDER` [see PR #1](https://github.com/FlexMeasures/flexmeasures-weather/pull/1) and [PR #11](https://github.com/FlexMeasures/flexmeasures-weather/pull/11).
- Record forecasts under a data source that belongs to an account of its own. Both have the name in the setting `WEATHER_DATA_SOURCE_NAME` [see PR #13](https://github.com/FlexMeasures/flexmeasures-weather/pull/13).
- Import forecasts regularly with a FlexMeasures automation of the type `weather-forecasts`, as an alternative to running the command yourself [see PR #21](https://github.com/FlexMeasures/flexmeasures-weather/pull/21).
- Clarify asset selection during weather sensor registration.
- Warn about matching sensors at the same location and save forecasts to the one on a weather station, or else to the sensor with the lowest ID.
- Mark registered weather sensors with a `weather_sensor` attribute, and only save forecasts to sensors on other asset types when they have it.
- Keep the API key out of the error of a weather request that cannot be sent, and call both weather APIs over HTTPS.
- Support pandas 3, by locking the requirements to FlexMeasures v1.2.0 (the first FlexMeasures version to support it) [see PR #27](https://github.com/FlexMeasures/flexmeasures-weather/pull/27).
- Register new sensors for temperature, cloud cover and irradiance with a resolution of zero, as their values stand for a moment, and let forecasts smooth wind speed (with the attribute `interpolate: monotone`, from FlexMeasures v1.3.0). Existing hourly sensors still get forecasts, and the new command `flexmeasures weather update-sensors` updates them, keeping their data [see PR #28](https://github.com/FlexMeasures/flexmeasures-weather/pull/28).
