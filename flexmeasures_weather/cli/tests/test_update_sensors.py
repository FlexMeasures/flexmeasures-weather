from datetime import timedelta

import pytest
from flexmeasures.data.models.generic_assets import GenericAsset, GenericAssetType
from flexmeasures.data.models.time_series import Sensor
from flexmeasures.data.schemas.attributes import validate_special_attributes

from ... import WEATHER_SENSOR_ATTRIBUTE
from ...sensor_specs import interpolation_attributes, mapping
from ..commands import add_weather_sensor, collect_weather_data, update_weather_sensors
from ...utils import weather
from .utils import mock_api_response

AVERAGE = {"interpolate": "monotone"}
MOMENT = {"cell-method": "point", "interpolate": "linear"}


def saved_attributes(db, sensor_id: int) -> dict:
    """Get the attributes that were committed, rather than those pending in the session."""
    db.session.rollback()
    db.session.expire_all()
    return db.session.get(Sensor, sensor_id).attributes


@pytest.mark.parametrize(
    "name, expected",
    [
        ("temperature", MOMENT),
        ("wind speed", AVERAGE),
        ("cloud cover", MOMENT),
        ("irradiance", MOMENT),
    ],
)
def test_new_sensors_say_how_to_interpolate(app, fresh_db, name, expected):
    args = ["--name", name, "--latitude", "30", "--longitude", "40"]
    result = app.test_cli_runner().invoke(add_weather_sensor, args)
    assert "Successfully created weather sensor" in result.output
    attributes = Sensor.query.filter_by(name=name).one().attributes
    assert {
        k: v for k, v in attributes.items() if k in interpolation_attributes
    } == expected
    assert attributes["daily_seasonality"] is True


def test_flexmeasures_accepts_the_attributes():
    for spec in mapping:
        for key in interpolation_attributes:
            if key in spec["attributes"]:
                validate_special_attributes(key, spec["attributes"][key])


def test_update_sensors(app, fresh_db, add_weather_sensors_fresh_db):
    """Existing sensors get the attributes once, keep their other attributes, and a dry run saves nothing."""
    temperature = add_weather_sensors_fresh_db["temperature"]
    wind = add_weather_sensors_fresh_db["wind"]
    temperature.attributes = {"daily_seasonality": True}
    fresh_db.session.commit()
    temperature_id, wind_id = temperature.id, wind.id
    runner = app.test_cli_runner()

    dry_run = runner.invoke(update_weather_sensors, ["--dry-run"])
    assert f"Would set on sensor temperature (ID {temperature_id})" in dry_run.output
    assert "Would update 2 weather sensor(s), and left 0 alone" in dry_run.output
    assert saved_attributes(fresh_db, temperature_id) == {"daily_seasonality": True}

    result = runner.invoke(update_weather_sensors)
    assert "Updated 2 weather sensor(s), and left 0 alone" in result.output
    assert saved_attributes(fresh_db, temperature_id) == {
        "daily_seasonality": True,
        **MOMENT,
    }
    assert saved_attributes(fresh_db, wind_id) == AVERAGE

    again = runner.invoke(update_weather_sensors)
    assert "Updated 0 weather sensor(s), and left 2 alone" in again.output


@pytest.mark.parametrize("on_asset", [False, True])
@pytest.mark.parametrize("own", [{"interpolate": "step-after"}, {"cell-method": "sum"}])
def test_update_sensors_keeps_own_settings(
    app, fresh_db, add_weather_sensors_fresh_db, own, on_asset
):
    """A choice made on the sensor, or on its asset, is left alone."""
    wind = add_weather_sensors_fresh_db["wind"]
    owner = wind.generic_asset if on_asset else wind
    owner.attributes = own
    fresh_db.session.commit()
    wind_id = wind.id
    result = app.test_cli_runner().invoke(update_weather_sensors)
    assert f"Leaving sensor wind speed (ID {wind_id})" in result.output
    assert saved_attributes(fresh_db, wind_id) == ({} if on_asset else own)


@pytest.mark.parametrize(
    "name, minutes, registered, updated",
    [
        ("temperature", 60, True, True),
        ("temperature", 60, False, False),  # may be the user's own measurements
        ("temperature", 15, True, False),  # not a resolution we save forecasts to
        ("humidity", 60, True, False),  # not a sensor we support
    ],
)
def test_update_sensors_only_updates_weather_sensors(
    app, fresh_db, name, minutes, registered, updated
):
    sensor = Sensor(
        name=name,
        generic_asset=GenericAsset(
            name="Site", generic_asset_type=GenericAssetType(name="site")
        ),
        event_resolution=timedelta(minutes=minutes),
        unit="°C",
        attributes={WEATHER_SENSOR_ATTRIBUTE: True} if registered else {},
    )
    fresh_db.session.add(sensor)
    fresh_db.session.commit()
    sensor_id = sensor.id
    app.test_cli_runner().invoke(update_weather_sensors)
    assert ("interpolate" in saved_attributes(fresh_db, sensor_id)) is updated


def test_importing_forecasts_leaves_attributes_alone(
    app, fresh_db, monkeypatch, run_as_cli, add_weather_sensors_fresh_db
):
    wind = add_weather_sensors_fresh_db["wind"]
    fresh_db.session.commit()
    wind_id, station = wind.id, wind.generic_asset
    monkeypatch.setitem(app.config, "WEATHERAPI_KEY", "dummy")
    monkeypatch.setitem(app.config, "WEATHER_PROVIDER", "WAPI")
    monkeypatch.setattr(weather, "call_api", mock_api_response)
    result = app.test_cli_runner().invoke(
        collect_weather_data,
        ["--location", f"{station.latitude},{station.longitude}"],
    )
    assert "Reported task get-weather-forecasts status as True" in result.output
    assert saved_attributes(fresh_db, wind_id) == {}
