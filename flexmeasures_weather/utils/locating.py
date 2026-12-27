from __future__ import annotations

from typing import Tuple, List, Optional

import click
from flask import current_app
from sqlalchemy import select

from flexmeasures.utils.grid_cells import LatLngGrid, get_cell_nums
from flexmeasures import Sensor
from flexmeasures.data.models.generic_assets import GenericAsset
from flexmeasures.data.queries.sensors import query_sensors_by_proximity
from flexmeasures.data import db
from flexmeasures.utils import flexmeasures_inflection

from .. import WEATHER_SENSOR_ATTRIBUTE, WEATHER_STATION_TYPE_NAME
from ..sensor_specs import mapping
from .modeling import get_weather_station_by_asset_id


def get_locations(
    location: str,
    num_cells: int,
    method: str,
) -> List[Tuple[float, float]]:
    """
    Get locations for getting forecasts for, by parsing the location string, which possibly opens a latitude/longitude grid with several neatly ordered locations.
    """
    if (
        location.count(",") == 0
        or location.count(",") != location.count(":") + 1
        or location.count(":") == 1
        and (
            location.find(",") > location.find(":")
            or location.find(",", location.find(",") + 1) < location.find(":")
        )
    ):
        raise Exception(
            '[FLEXMEASURES-WEATHER] location parameter "%s" seems malformed. Please use "latitude,longitude" or '
            ' "top-left-latitude,top-left-longitude:bottom-right-latitude,bottom-right-longitude"'
            % location
        )

    location_identifiers = tuple(location.split(":"))

    if len(location_identifiers) == 1:
        ll = location_identifiers[0].split(",")
        locations = [(float(ll[0]), float(ll[1]))]
        click.echo("[FLEXMEASURES-WEATHER] Only one location: %s,%s." % locations[0])
    elif len(location_identifiers) == 2:
        click.echo(
            "[FLEXMEASURES-WEATHER] Making a grid of locations between top/left %s and bottom/right %s ..."
            % location_identifiers
        )
        top_left = tuple(float(s) for s in location_identifiers[0].split(","))
        if len(top_left) != 2:
            raise Exception(
                "[FLEXMEASURES-WEATHER] top-left parameter '%s' is invalid."
                % location_identifiers[0]
            )
        bottom_right = tuple(float(s) for s in location_identifiers[1].split(","))
        if len(bottom_right) != 2:
            raise Exception(
                "[FLEXMEASURES-WEATHER] bottom-right parameter '%s' is invalid."
                % location_identifiers[1]
            )

        num_lat, num_lng = get_cell_nums(top_left, bottom_right, num_cells)

        locations = LatLngGrid(
            top_left=top_left,
            bottom_right=bottom_right,
            num_cells_lat=num_lat,
            num_cells_lng=num_lng,
        ).get_locations(method)
    else:
        raise Exception(
            "[FLEXMEASURES-WEATHER] location parameter '%s' has too many locations."
            % location
        )
    return locations


def is_on_weather_station(sensor: Sensor) -> bool:
    """Tell whether the sensor belongs to an asset of the weather station type."""
    asset_type = sensor.generic_asset.generic_asset_type
    return asset_type is not None and asset_type.name == WEATHER_STATION_TYPE_NAME


def is_registered_weather_sensor(sensor: Sensor) -> bool:
    """Tell whether register-weather-sensor created or marked this sensor."""
    return bool((sensor.attributes or {}).get(WEATHER_SENSOR_ATTRIBUTE))


def find_weather_sensor_by_location(
    location: Tuple[float, float],
    max_degree_difference_for_nearest_weather_sensor: float,
    sensor_name: str,
) -> Sensor | None:
    """
    Find a matching sensor at the exact location, or on a nearby weather station.
    """
    exact_query = query_sensors_by_proximity(
        latitude=location[0],
        longitude=location[1],
        generic_asset_type_name=None,
        sensor_name=sensor_name,
    ).filter(
        GenericAsset.latitude == location[0],
        GenericAsset.longitude == location[1],
    )
    exact_sensors = []
    for sensor in db.session.scalars(exact_query.order_by(None).order_by(Sensor.id)):
        # Sensors on other asset types may be the user's own measurements, so only take those registered for weather forecasts.
        if is_on_weather_station(sensor) or is_registered_weather_sensor(sensor):
            exact_sensors.append(sensor)
        else:
            current_app.logger.info(
                f"[FLEXMEASURES-WEATHER] Skipping sensor {sensor.name} (ID {sensor.id}) on asset {sensor.generic_asset.name} (ID {sensor.generic_asset.id}), "
                "as it was not registered as a weather sensor. Run register-weather-sensor with --asset-id to use it."
            )
    # Prefer sensors on a weather station, as registration does; the sort is stable, so ties keep the lowest ID first.
    exact_sensors.sort(key=lambda sensor: not is_on_weather_station(sensor))
    if len(exact_sensors) > 1:
        current_app.logger.warning(
            f"[FLEXMEASURES-WEATHER] Multiple '{sensor_name}' sensors found at {location}; "
            f"using sensor ID {exact_sensors[0].id} on asset "
            f"{exact_sensors[0].generic_asset.name} "
            f"(ID {exact_sensors[0].generic_asset.id})."
        )
    if exact_sensors:
        return exact_sensors[0]

    weather_sensor: Optional[Sensor] = Sensor.find_closest(
        generic_asset_type_name=WEATHER_STATION_TYPE_NAME,
        sensor_name=sensor_name,
        lat=location[0],
        lng=location[1],
        n=1,
    )
    if weather_sensor is None:
        current_app.logger.warning(
            "[FLEXMEASURES-WEATHER] No weather sensor set up yet for measuring %s. Try the register-weather-sensor CLI task."
            % sensor_name
        )
        return None
    weather_station: GenericAsset = weather_sensor.generic_asset
    if (
        abs(location[0] - weather_station.location[0])
        > max_degree_difference_for_nearest_weather_sensor
        or abs(location[1] - weather_station.location[1])
        > max_degree_difference_for_nearest_weather_sensor
    ):
        current_app.logger.warning(
            f"[FLEXMEASURES-WEATHER] We found a weather station, but no sufficiently close weather sensor found (within {max_degree_difference_for_nearest_weather_sensor} {flexmeasures_inflection.pluralize('degree', max_degree_difference_for_nearest_weather_sensor)} distance) for measuring {sensor_name}! We're looking for: {location}, closest available: ({weather_station.location})"
        )
        return None
    return weather_sensor


def find_all_weather_sensors() -> List[Sensor]:
    """Find each sensor that weather forecasts can be saved to: with a supported name and resolution, on a weather station or registered."""
    sensors = db.session.scalars(
        select(Sensor)
        .filter(Sensor.name.in_([spec["fm_sensor_name"] for spec in mapping]))
        .order_by(Sensor.id)
    )
    resolutions = {spec["fm_sensor_name"]: spec["event_resolution"] for spec in mapping}
    return [
        sensor
        for sensor in sensors
        if sensor.event_resolution == resolutions[sensor.name]
        and (is_on_weather_station(sensor) or is_registered_weather_sensor(sensor))
    ]


def get_location_by_asset_id(asset_id: int) -> Tuple[float, float]:
    """Get location for forecasting by passing an asset id"""
    asset = get_weather_station_by_asset_id(asset_id)
    return (asset.latitude, asset.longitude)
