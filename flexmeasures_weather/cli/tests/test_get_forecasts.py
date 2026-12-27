import logging
from datetime import timedelta

import pytest
from flexmeasures.data.models.time_series import Sensor, TimedBelief
from flexmeasures.data.models.generic_assets import GenericAsset, GenericAssetType
from flexmeasures.data.schemas.attributes import validate_special_attributes

from ... import WEATHER_SENSOR_ATTRIBUTE
from ...sensor_specs import get_interpolation_attributes, mapping
from ..commands import collect_weather_data
from ...utils import weather
from .utils import mock_api_response

"""
Useful resource: https://flask.palletsprojects.com/en/2.0.x/testing/#testing-cli-commands
"""


def test_get_weather_forecasts_to_db(
    app, fresh_db, monkeypatch, run_as_cli, add_weather_sensors_fresh_db
):
    """
    Test if we can process forecast and save them to the database.
    """
    wind_sensor = add_weather_sensors_fresh_db["wind"]
    fresh_db.session.flush()
    wind_sensor_id = wind_sensor.id
    weather_station = wind_sensor.generic_asset
    messages = [
        f"Using sensor {sensor.name} (ID {sensor.id}) on asset "
        f"{weather_station.name} (ID {weather_station.id}, "
        f"location {weather_station.latitude}, {weather_station.longitude})."
        for sensor in add_weather_sensors_fresh_db.values()
    ]

    monkeypatch.setitem(app.config, "WEATHERAPI_KEY", "dummy")
    monkeypatch.setitem(app.config, "WEATHER_PROVIDER", "OWM")
    monkeypatch.setattr(weather, "call_api", mock_api_response)

    runner = app.test_cli_runner()
    result = runner.invoke(
        collect_weather_data,
        ["--location", f"{weather_station.latitude},{weather_station.longitude}"],
    )
    print(result.output)
    assert "Reported task get-weather-forecasts status as True" in result.output
    for message in messages:
        assert result.output.count(message) == 1
        assert result.output.index(message) < result.output.index("Processing forecast")

    beliefs = (
        fresh_db.session.query(TimedBelief)
        .filter(TimedBelief.sensor_id == wind_sensor_id)
        .all()
    )
    assert len(beliefs) == 2
    for wind_speed in (100, 90):
        assert wind_speed in [belief.event_value for belief in beliefs]


def test_get_weather_forecasts_wapi_mapping(
    app, fresh_db, monkeypatch, run_as_cli, add_weather_sensors_fresh_db
):
    """
    Test that WeatherAPI provider-specific field names are mapped independently.
    """
    wind_sensor = add_weather_sensors_fresh_db["wind"]
    fresh_db.session.flush()
    wind_sensor_id = wind_sensor.id
    weather_station = wind_sensor.generic_asset

    monkeypatch.setitem(app.config, "WEATHERAPI_KEY", "dummy")
    monkeypatch.setitem(app.config, "WEATHER_PROVIDER", "WAPI")
    monkeypatch.setattr(weather, "call_api", mock_api_response)

    runner = app.test_cli_runner()
    result = runner.invoke(
        collect_weather_data,
        ["--location", f"{weather_station.latitude},{weather_station.longitude}"],
    )
    assert "Reported task get-weather-forecasts status as True" in result.output

    beliefs = (
        fresh_db.session.query(TimedBelief)
        .filter(TimedBelief.sensor_id == wind_sensor_id)
        .all()
    )
    assert len(beliefs) == 2
    expected_values = [pytest.approx(100 / 3.6), pytest.approx(90 / 3.6)]
    assert [belief.event_value for belief in beliefs] == expected_values


def test_ambiguous_temperature_does_not_block_wind_forecasts(
    app, fresh_db, monkeypatch, run_as_cli, add_weather_sensors_fresh_db, caplog
):
    wind = add_weather_sensors_fresh_db["wind"]
    station = wind.generic_asset
    site = GenericAsset(
        name="Site",
        generic_asset_type=GenericAssetType(name="site"),
        latitude=station.latitude,
        longitude=station.longitude,
    )
    other_temperature = Sensor(
        name="temperature",
        generic_asset=site,
        unit="°C",
        event_resolution=timedelta(hours=1),
        attributes={WEATHER_SENSOR_ATTRIBUTE: True},
    )
    fresh_db.session.add(other_temperature)
    fresh_db.session.flush()
    wind_id = wind.id
    temperature_id = add_weather_sensors_fresh_db["temperature"].id
    other_temperature_id = other_temperature.id
    location = f"{station.latitude},{station.longitude}"
    monkeypatch.setitem(app.config, "WEATHERAPI_KEY", "dummy")
    monkeypatch.setitem(app.config, "WEATHER_PROVIDER", "OWM")
    monkeypatch.setattr(weather, "call_api", mock_api_response)
    with caplog.at_level(logging.WARNING):
        result = app.test_cli_runner().invoke(
            collect_weather_data, ["--location", location]
        )
    assert "Reported task get-weather-forecasts status as True" in result.output
    assert "Multiple 'temperature' sensors" in caplog.text
    assert f"using sensor ID {temperature_id}" in caplog.text
    assert fresh_db.session.query(TimedBelief).filter_by(sensor_id=wind_id).count() == 2
    assert (
        fresh_db.session.query(TimedBelief).filter_by(sensor_id=temperature_id).count()
        == 2
    )
    assert (
        fresh_db.session.query(TimedBelief)
        .filter_by(sensor_id=other_temperature_id)
        .count()
        == 0
    )


def test_get_weather_forecasts_on_non_station_asset(
    app, fresh_db, monkeypatch, run_as_cli, add_weather_sensors_fresh_db
):
    sensor = add_weather_sensors_fresh_db["temperature"]
    asset = sensor.generic_asset
    fresh_db.session.flush()
    asset.generic_asset_type = GenericAssetType(name="site")
    sensor.attributes = {WEATHER_SENSOR_ATTRIBUTE: True}
    fresh_db.session.flush()
    sensor_id = sensor.id
    asset_id = asset.id
    assert asset_id != asset.generic_asset_type_id
    monkeypatch.setitem(app.config, "WEATHERAPI_KEY", "dummy")
    monkeypatch.setitem(app.config, "WEATHER_PROVIDER", "OWM")
    monkeypatch.setattr(weather, "call_api", mock_api_response)

    result = app.test_cli_runner().invoke(
        collect_weather_data, ["--asset-id", str(asset_id)]
    )

    assert "Reported task get-weather-forecasts status as True" in result.output
    assert "on asset Test weather station" in result.output
    assert (
        fresh_db.session.query(TimedBelief).filter_by(sensor_id=sensor_id).count() == 2
    )


def test_own_site_sensor_does_not_receive_forecasts(
    app, fresh_db, monkeypatch, run_as_cli, add_weather_sensors_fresh_db
):
    """A site's own 15-minute temperature sensor near a station is left alone, and does not fail the run."""
    temperature = add_weather_sensors_fresh_db["temperature"]
    station = temperature.generic_asset
    own_sensor = Sensor(
        name="temperature",
        generic_asset=GenericAsset(
            name="Site",
            generic_asset_type=GenericAssetType(name="site"),
            latitude=station.latitude + 0.1,
            longitude=station.longitude,
        ),
        unit="°C",
        event_resolution=timedelta(minutes=15),
    )
    fresh_db.session.add(own_sensor)
    fresh_db.session.flush()
    own_sensor_id = own_sensor.id
    temperature_id = temperature.id
    location = f"{station.latitude + 0.1},{station.longitude}"
    monkeypatch.setitem(app.config, "WEATHERAPI_KEY", "dummy")
    monkeypatch.setitem(app.config, "WEATHER_PROVIDER", "OWM")
    monkeypatch.setattr(weather, "call_api", mock_api_response)

    result = app.test_cli_runner().invoke(
        collect_weather_data, ["--location", location]
    )

    assert "Reported task get-weather-forecasts status as True" in result.output
    assert (
        fresh_db.session.query(TimedBelief).filter_by(sensor_id=temperature_id).count()
        == 2
    )
    assert (
        fresh_db.session.query(TimedBelief).filter_by(sensor_id=own_sensor_id).count()
        == 0
    )


def test_get_weather_forecasts_no_close_sensors(
    app, db, monkeypatch, run_as_cli, add_weather_sensors_fresh_db, caplog
):
    """
    Looking for a location too far away from existing weather station.
    Check we get a warning.
    """
    weather_station = add_weather_sensors_fresh_db["wind"].generic_asset

    monkeypatch.setitem(app.config, "WEATHERAPI_KEY", "dummy")
    monkeypatch.setitem(app.config, "WEATHER_PROVIDER", "OWM")
    monkeypatch.setattr(weather, "call_api", mock_api_response)

    runner = app.test_cli_runner()
    with caplog.at_level(logging.WARNING):
        result = runner.invoke(
            collect_weather_data,
            [
                "--location",
                f"{weather_station.latitude - 5},{weather_station.longitude}",
            ],
        )
        print(result.output)
        assert "Reported task get-weather-forecasts status as True" in result.output
        assert "no sufficiently close weather sensor found" in caplog.text


AVERAGE = {"interpolate": "monotone"}
MOMENT = {"cell-method": "point", "interpolate": "linear"}


@pytest.mark.parametrize(
    "provider, own_attributes, expected_temperature",
    [
        ("OWM", {}, AVERAGE),
        ("WAPI", {}, MOMENT),
        # a sensor's own choice is left alone
        ("WAPI", {"interpolate": "step-after"}, {"interpolate": "step-after"}),
        ("WAPI", {"cell-method": "mean"}, {"cell-method": "mean"}),
    ],
)
def test_sensors_say_how_to_interpolate(
    app,
    fresh_db,
    monkeypatch,
    run_as_cli,
    add_weather_sensors_fresh_db,
    provider,
    own_attributes,
    expected_temperature,
):
    """Importing forecasts sets the attributes for interpolation on existing sensors, once, and keeps their other attributes."""
    temperature = add_weather_sensors_fresh_db["temperature"]
    wind = add_weather_sensors_fresh_db["wind"]
    temperature.attributes = {"daily_seasonality": True, **own_attributes}
    fresh_db.session.commit()
    temperature_id, wind_id = temperature.id, wind.id
    station = wind.generic_asset
    args = ["--location", f"{station.latitude},{station.longitude}"]
    monkeypatch.setitem(app.config, "WEATHERAPI_KEY", "dummy")
    monkeypatch.setitem(app.config, "WEATHER_PROVIDER", provider)
    monkeypatch.setattr(weather, "call_api", mock_api_response)

    runner = app.test_cli_runner()
    first = runner.invoke(collect_weather_data, args)
    assert "Reported task get-weather-forecasts status as True" in first.output
    fresh_db.session.rollback()  # only what the command committed counts
    fresh_db.session.expire_all()

    assert fresh_db.session.get(Sensor, temperature_id).attributes == {
        "daily_seasonality": True,
        **expected_temperature,
    }
    assert fresh_db.session.get(Sensor, wind_id).attributes == AVERAGE
    assert f"Set on sensor wind speed (ID {wind_id})" in first.output
    second = runner.invoke(collect_weather_data, args)
    assert "Set on sensor" not in second.output


@pytest.mark.parametrize("provider", ["OWM", "WAPI"])
def test_irradiance_is_for_a_moment(provider):
    """We compute irradiance for the start of the hour, whichever provider the cloud cover comes from."""
    assert get_interpolation_attributes("irradiance", provider) == MOMENT


def test_flexmeasures_accepts_the_interpolation_attributes():
    for spec in mapping:
        for provider in ("OWM", "WAPI"):
            attributes = get_interpolation_attributes(spec["fm_sensor_name"], provider)
            for key, value in attributes.items():
                validate_special_attributes(key, value)
