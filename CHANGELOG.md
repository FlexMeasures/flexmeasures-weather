# Changelog

## Unreleased

- Clarify asset selection during weather sensor registration.
- Warn about matching sensors at the same location and save forecasts to the one on a weather station, or else to the sensor with the lowest ID.
- Mark registered weather sensors with a `weather_sensor` attribute, and only save forecasts to sensors on other asset types when they have it.
- Keep the API key out of the error of a weather request that cannot be sent, and call both weather APIs over HTTPS.
