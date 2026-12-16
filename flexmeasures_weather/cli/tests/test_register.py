import pytest
from flexmeasures import Asset, Sensor
from flexmeasures.data.models.generic_assets import GenericAssetType

from ..commands import add_weather_sensor
from .utils import cli_params_from_dict


"""
Useful resource: https://flask.palletsprojects.com/en/2.0.x/testing/#testing-cli-commands
"""

sensor_params = {"name": "wind speed", "latitude": 30, "longitude": 40}


@pytest.mark.parametrize(
    "invalid_param, invalid_value, expected_msg",
    [
        ("name", "windd-speed", "not supported by flexmeasures-weather"),
        ("latitude", 93, "less than or equal to 90"),
        ("timezone", "Erope/Amsterdam", "is unknown"),
    ],
)
def test_register_weather_sensor_invalid_data(
    app, db, invalid_param, invalid_value, expected_msg
):
    test_sensor_params = sensor_params.copy()
    test_sensor_params[invalid_param] = invalid_value
    runner = app.test_cli_runner()
    result = runner.invoke(add_weather_sensor, cli_params_from_dict(test_sensor_params))
    assert "Aborted" in result.output
    assert expected_msg in result.output


def test_register_weather_sensor(app, fresh_db):
    runner = app.test_cli_runner()
    result = runner.invoke(add_weather_sensor, cli_params_from_dict(sensor_params))
    assert "Successfully created weather sensor with ID" in result.output
    sensor = Sensor.query.filter(Sensor.name == sensor_params["name"]).one_or_none()
    assert sensor is not None


def test_register_weather_sensor_twice(app, fresh_db):
    runner = app.test_cli_runner()
    result = runner.invoke(add_weather_sensor, cli_params_from_dict(sensor_params))
    assert "Successfully created weather sensor with ID" in result.output
    result = runner.invoke(add_weather_sensor, cli_params_from_dict(sensor_params))
    assert "already exists" in result.output


def test_register_weather_sensor_by_asset_id(app, fresh_db):
    # Create other assets first, so the station's id differs from its type's id
    building = GenericAssetType(name="building")
    fresh_db.session.add_all(
        [Asset(name=f"Site {i}", generic_asset_type=building) for i in range(2)]
    )
    fresh_db.session.commit()
    runner = app.test_cli_runner()
    result = runner.invoke(add_weather_sensor, cli_params_from_dict(sensor_params))
    station = Sensor.query.filter(Sensor.name == "wind speed").one().generic_asset
    assert station.id != station.generic_asset_type_id

    result = runner.invoke(
        add_weather_sensor,
        cli_params_from_dict({"name": "temperature", "asset-id": str(station.id)}),
    )

    assert "Successfully created weather sensor with ID" in result.output
    sensor = Sensor.query.filter(Sensor.name == "temperature").one()
    assert sensor.generic_asset == station
