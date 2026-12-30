from datetime import datetime, timedelta, timezone

import pytest
from flexmeasures.data.models.audit_log import AssetAuditLog
from flexmeasures.data.models.data_sources import DataSource
from flexmeasures.data.models.generic_assets import GenericAsset, GenericAssetType
from flexmeasures.data.models.time_series import Sensor, TimedBelief
from flexmeasures.data.schemas.attributes import validate_special_attributes
from sqlalchemy import select, text
from timely_beliefs.beliefs.materialized_views import (
    create_mview_ddl,
    create_mview_indexes_ddl,
    drop_mview_ddl,
)

from ... import WEATHER_SENSOR_ATTRIBUTE
from ...sensor_specs import mapping
from ..commands import add_weather_sensor, collect_weather_data, update_weather_sensors
from ...utils import weather
from .utils import mock_api_response

ZERO, HOUR = timedelta(0), timedelta(hours=1)
SMOOTH = {"interpolate": "monotone"}
NOON = datetime(2026, 6, 1, 12, tzinfo=timezone.utc)


def saved(db, sensor_id: int) -> Sensor:
    """Get the sensor as committed, rather than with changes pending in the session."""
    db.session.rollback()
    db.session.expire_all()
    return db.session.get(Sensor, sensor_id)


def add_forecasts(db, sensor: Sensor) -> DataSource:
    """Record forecasts of three hours, each made at four moments an hour apart, and once 24 hours and 5 minutes earlier."""
    source = DataSource(name="Weather", type="forecaster")
    db.session.add_all(
        [
            TimedBelief(
                sensor=sensor,
                source=source,
                event_start=NOON + event * HOUR,
                belief_time=NOON - lead * HOUR - (lead == 24) * timedelta(minutes=5),
                event_value=100 * event + lead,
            )
            for event in range(3)
            for lead in (24, 3, 2, 1, 0)  # in the order of recording
        ]
    )
    db.session.commit()
    return source


def recorded(sensor: Sensor, **kwargs) -> list[tuple]:
    df = sensor.search_beliefs(
        most_recent_beliefs_only=False, **kwargs
    ).convert_index_from_belief_horizon_to_time()
    return sorted(
        (row.event_start, row.belief_time, row.event_value)
        for row in df.reset_index().itertuples()
    )


@pytest.mark.parametrize(
    "name, resolution",
    [
        ("temperature", ZERO),
        ("wind speed", HOUR),
        ("cloud cover", ZERO),
        ("irradiance", ZERO),
    ],
)
def test_resolution_of_new_sensors(app, fresh_db, name, resolution):
    args = ["--name", name, "--latitude", "30", "--longitude", "40"]
    result = app.test_cli_runner().invoke(add_weather_sensor, args)
    assert "Successfully created weather sensor" in result.output
    sensor = Sensor.query.filter_by(name=name).one()
    assert sensor.event_resolution == resolution
    assert sensor.attributes.get("interpolate") == (
        "monotone" if name == "wind speed" else None
    )
    assert sensor.attributes["daily_seasonality"] is True


def test_flexmeasures_accepts_the_attributes():
    for spec in mapping:
        for key, value in spec["attributes"].items():
            validate_special_attributes(key, value)


def test_update_sensors(app, fresh_db, add_weather_sensors_fresh_db):
    """Updating keeps each belief's event start, value and recording time, and finds the most recent beliefs as before."""
    temperature = add_weather_sensors_fresh_db["temperature"]
    wind = add_weather_sensors_fresh_db["wind"]
    add_forecasts(fresh_db, temperature)
    temperature_id, wind_id = temperature.id, wind.id
    before = recorded(temperature)
    most_recent = list(temperature.search_beliefs()["event_value"])
    assert len(before) == 15
    assert most_recent == [0, 100, 200]
    runner = app.test_cli_runner()

    # with --yes, as the question for confirmation would also keep the sensors as they are
    result = runner.invoke(update_weather_sensors, ["--dry-run", "--yes"])
    assert f"temperature (ID {temperature_id})" in result.output
    assert "gets a resolution of zero" in result.output
    assert "gets a smooth curve in forecasts" in result.output
    assert "Dry run: nothing was changed" in result.output
    assert saved(fresh_db, temperature_id).event_resolution == HOUR
    result = runner.invoke(update_weather_sensors, input="n\n")
    assert "Update 2 weather sensor(s)?" in result.output
    assert result.exit_code != 0
    assert saved(fresh_db, temperature_id).event_resolution == HOUR
    assert not saved(fresh_db, wind_id).attributes

    result = runner.invoke(update_weather_sensors, ["--yes"])
    assert "Updated 2 weather sensor(s), with 15 recorded value(s)" in result.output
    wind = saved(fresh_db, wind_id)
    assert (wind.event_resolution, wind.attributes) == (HOUR, SMOOTH)
    temperature = saved(fresh_db, temperature_id)
    assert temperature.event_resolution == ZERO
    assert recorded(temperature) == before
    assert list(temperature.search_beliefs()["event_value"]) == most_recent
    events = fresh_db.session.scalars(select(AssetAuditLog.event)).all()
    assert any("Set resolution of sensor 'temperature'" in e for e in events)

    result = runner.invoke(update_weather_sensors, ["--yes"])
    assert f"wind speed (ID {wind_id})" in result.output
    assert "No weather sensors to update" in result.output
    assert recorded(saved(fresh_db, temperature_id)) == before


def test_update_sensors_refreshes_view(app, fresh_db, add_weather_sensors_fresh_db):
    """On servers with a view of the most recent beliefs, converted beliefs are still found."""
    temperature = add_weather_sensors_fresh_db["temperature"]
    add_forecasts(fresh_db, temperature)
    sensor_id = temperature.id
    fresh_db.session.execute(text(create_mview_ddl(TimedBelief)))
    fresh_db.session.execute(text(create_mview_indexes_ddl()))
    fresh_db.session.commit()
    try:
        app.test_cli_runner().invoke(update_weather_sensors, ["--yes"])
        found = list(saved(fresh_db, sensor_id).search_beliefs()["event_value"])
        assert found == [0, 100, 200]
    finally:
        fresh_db.session.rollback()
        fresh_db.session.execute(text(drop_mview_ddl()))
        fresh_db.session.commit()


def test_update_sensors_with_another_reference_time(
    app, fresh_db, add_weather_sensors_fresh_db
):
    """Horizons that do not count from the end of the event stay as they are."""
    station = add_weather_sensors_fresh_db["wind"].generic_asset
    sensor = Sensor(
        name="irradiance",
        generic_asset=station,
        event_resolution=HOUR,
        knowledge_horizon=timedelta(hours=2),
        unit="W/m²",
    )
    fresh_db.session.add(sensor)
    add_forecasts(fresh_db, sensor)
    before, sensor_id = recorded(sensor), sensor.id
    app.test_cli_runner().invoke(update_weather_sensors, ["--yes"])
    sensor = saved(fresh_db, sensor_id)
    assert sensor.event_resolution == ZERO
    assert recorded(sensor) == before


def test_update_selected_sensors(app, fresh_db, add_weather_sensors_fresh_db):
    fresh_db.session.commit()
    ids = {name: s.id for name, s in add_weather_sensors_fresh_db.items()}
    runner = app.test_cli_runner()
    result = runner.invoke(
        update_weather_sensors, ["--yes", "--sensor", str(ids["wind"])]
    )
    assert "Updated 1 weather sensor(s)" in result.output
    assert saved(fresh_db, ids["wind"]).attributes == SMOOTH
    assert saved(fresh_db, ids["temperature"]).event_resolution == HOUR
    result = runner.invoke(update_weather_sensors, ["--yes", "--sensor", "9999"])
    assert "Not an hourly weather sensor: 9999" in result.output
    assert result.exit_code != 0


@pytest.mark.parametrize("on_asset", [False, True])
@pytest.mark.parametrize("own", [{"interpolate": "step-after"}, {"cell-method": "sum"}])
def test_update_sensors_keeps_own_settings(
    app, fresh_db, add_weather_sensors_fresh_db, own, on_asset
):
    """A choice made on the sensor, or on its asset, is left alone."""
    temperature = add_weather_sensors_fresh_db["temperature"]
    owner = temperature.generic_asset if on_asset else temperature
    owner.attributes = own
    fresh_db.session.commit()
    sensor_id = temperature.id
    result = app.test_cli_runner().invoke(update_weather_sensors, ["--yes"])
    assert (
        f"temperature (ID {sensor_id}) on asset Test weather station" in result.output
    )
    assert "is left alone, as it has settings of its own" in result.output
    assert saved(fresh_db, sensor_id).event_resolution == HOUR


@pytest.mark.parametrize("registered", [True, False])
def test_update_sensors_skips_own_measurements(app, fresh_db, registered):
    """On assets other than weather stations, only sensors registered for weather forecasts are updated."""
    sensor = Sensor(
        name="temperature",
        generic_asset=GenericAsset(
            name="Site", generic_asset_type=GenericAssetType(name="site")
        ),
        event_resolution=HOUR,
        unit="°C",
        attributes={WEATHER_SENSOR_ATTRIBUTE: True} if registered else {},
    )
    fresh_db.session.add(sensor)
    fresh_db.session.commit()
    sensor_id = sensor.id
    app.test_cli_runner().invoke(update_weather_sensors, ["--yes"])
    expected = ZERO if registered else HOUR
    assert saved(fresh_db, sensor_id).event_resolution == expected


@pytest.mark.parametrize("update_first", [True, False])
def test_importing_forecasts_before_and_after_updating(
    app, fresh_db, monkeypatch, run_as_cli, add_weather_sensors_fresh_db, update_first
):
    """Imports work for hourly and for updated sensors, record the same moments, and leave the sensors as they are."""
    temperature = add_weather_sensors_fresh_db["temperature"]
    fresh_db.session.commit()
    sensor_id, station = temperature.id, temperature.generic_asset
    location = f"{station.latitude},{station.longitude}"
    monkeypatch.setitem(app.config, "WEATHERAPI_KEY", "dummy")
    monkeypatch.setitem(app.config, "WEATHER_PROVIDER", "WAPI")
    monkeypatch.setattr(weather, "call_api", mock_api_response)
    runner = app.test_cli_runner()
    if update_first:
        runner.invoke(update_weather_sensors, ["--yes"])
    result = runner.invoke(collect_weather_data, ["--location", location])
    assert "Reported task get-weather-forecasts status as True" in result.output
    sensor = saved(fresh_db, sensor_id)
    assert sensor.event_resolution == (ZERO if update_first else HOUR)
    beliefs = recorded(sensor)
    assert [value for _, _, value in beliefs] == [40, 42]
    assert len({belief_time for _, belief_time, _ in beliefs}) == 1
    assert abs(beliefs[0][1] - beliefs[0][0]) < timedelta(minutes=2)
