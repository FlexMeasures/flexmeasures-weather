from flask import current_app

from flask.cli import with_appcontext
import click
from flexmeasures.data.models.time_series import Sensor

from flexmeasures.data.transactional import task_with_status_report
from flexmeasures.data.config import db

from .. import WEATHER_SENSOR_ATTRIBUTE, flexmeasures_weather_bp
from .schemas.weather_sensor import WeatherSensorSchema
from ..utils.modeling import (
    get_or_create_weather_station,
    get_weather_station_by_asset_id,
)
from ..utils.locating import (
    find_all_weather_sensors,
    get_locations,
    get_location_by_asset_id,
)
from ..utils.filing import make_file_path
from ..utils.weather import (
    save_forecasts_in_db,
    save_forecasts_as_json,
    get_supported_sensor_spec,
    set_missing_interpolation_attributes,
)
from ..sensor_specs import mapping

"""
TODO: allow to also pass an asset ID or name for the weather station (instead of location) to both commands?
      See https://github.com/FlexMeasures/flexmeasures-weather
"""

supported_sensors_list = ", ".join(
    [str(sensor_specs["fm_sensor_name"]) for sensor_specs in mapping]
)


@flexmeasures_weather_bp.cli.command("register-weather-sensor")
@with_appcontext
@click.option(
    "--name",
    required=True,
    help=f"Name of the sensor. Has to be from the supported list ({supported_sensors_list})",
)
@click.option(
    "--asset-id",
    required=False,
    type=int,
    help="The ID of the asset for the sensor (you can also give its location).",
)
@click.option(
    "--latitude",
    required=False,
    type=float,
    help="Latitude of where you want to measure.",
)
@click.option(
    "--longitude",
    required=False,
    type=float,
    help="Longitude of where you want to measure.",
)
@click.option(
    "--timezone",
    default="UTC",
    help="The timezone of the sensor data as string, e.g. 'UTC' (default) or 'Europe/Amsterdam'",
)
def add_weather_sensor(**args):
    """
    Add a weather sensor.
    This will first create a weather station asset if none exists at the location yet.

    """
    errors = WeatherSensorSchema().validate(args)
    if errors:
        click.echo(
            f"[FLEXMEASURES-WEATHER] Please correct the following errors:\n{errors}.\n Use the --help flag to learn more."
        )
        raise click.Abort
    if args["asset_id"] is not None:
        weather_station = get_weather_station_by_asset_id(args["asset_id"])
    elif args["latitude"] is not None and args["longitude"] is not None:
        weather_station = get_or_create_weather_station(
            args["latitude"], args["longitude"]
        )
    else:
        raise Exception(
            "Arguments are missing to register a weather sensor. Provide either '--asset-id' or ('--latitude' and '--longitude')."
        )

    sensor = Sensor.query.filter(
        Sensor.name == args["name"].lower(),
        Sensor.generic_asset == weather_station,
    ).one_or_none()
    if sensor:
        click.echo(
            f"[FLEXMEASURES-WEATHER] A '{args['name']}' weather sensor already exists on asset {weather_station.name} (ID {weather_station.id})."
        )
        if not (sensor.attributes or {}).get(WEATHER_SENSOR_ATTRIBUTE):
            # Sensors registered before the marker existed get it here, so they receive forecasts.
            sensor.attributes = {
                **(sensor.attributes or {}),
                WEATHER_SENSOR_ATTRIBUTE: True,
            }
            db.session.commit()
            click.echo(
                f"[FLEXMEASURES-WEATHER] Marked sensor {sensor.id} as a weather sensor, so it receives forecasts."
            )
        return
    fm_sensor_specs = get_supported_sensor_spec(args["name"])
    fm_sensor_specs["generic_asset"] = weather_station
    fm_sensor_specs["timezone"] = args["timezone"]
    fm_sensor_specs["name"] = fm_sensor_specs.pop("fm_sensor_name")
    fm_sensor_specs.pop("OWM_sensor_name")
    fm_sensor_specs.pop("WAPI_sensor_name")
    sensor = Sensor(**fm_sensor_specs)
    sensor.attributes = {
        **fm_sensor_specs["attributes"],
        WEATHER_SENSOR_ATTRIBUTE: True,
    }

    db.session.add(sensor)
    db.session.commit()
    click.echo(
        f"[FLEXMEASURES-WEATHER] Successfully created weather sensor with ID {sensor.id}, on asset {weather_station.name} (ID {weather_station.id})"
    )


@flexmeasures_weather_bp.cli.command("update-sensors")
@with_appcontext
@click.option(
    "--dry-run",
    is_flag=True,
    help="Only list what would change, without saving it.",
)
def update_weather_sensors(dry_run: bool):
    """
    Let existing weather sensors say how their signal moves between their hourly values.

    New sensors get these attributes (interpolate, and cell-method where needed) when they are registered.
    FlexMeasures (from v1.3.0) uses them to forecast with a signal that moves gradually, rather than one that jumps every hour.
    Sensors that have either attribute already (or whose asset does) are left alone.
    """
    updated = skipped = 0
    for sensor in find_all_weather_sensors():
        asset = sensor.generic_asset
        label = f"sensor {sensor.name} (ID {sensor.id}) on asset {asset.name} (ID {asset.id})"
        attributes = set_missing_interpolation_attributes(sensor)
        if attributes:
            updated += 1
            settings = ", ".join(f"{key}: {value}" for key, value in attributes.items())
            click.echo(
                f"[FLEXMEASURES-WEATHER] {'Would set' if dry_run else 'Setting'} on {label}: {settings}."
            )
        else:
            skipped += 1
            click.echo(
                f"[FLEXMEASURES-WEATHER] Leaving {label} alone, as it has settings of its own."
            )
    if dry_run:
        db.session.rollback()
    else:
        db.session.commit()
    click.echo(
        f"[FLEXMEASURES-WEATHER] {'Would update' if dry_run else 'Updated'} {updated} weather sensor(s), and left {skipped} alone."
    )


@flexmeasures_weather_bp.cli.command("get-weather-forecasts")
@with_appcontext
@click.option(
    "--location",
    type=str,
    required=False,
    help='Measurement location(s). "latitude,longitude" or "top-left-latitude,top-left-longitude:'
    'bottom-right-latitude,bottom-right-longitude." The first format defines one location to measure.'
    " The second format defines a region of interest with several (>=4) locations"
    ' (see also the "method" and "num_cells" parameters for details on how to use this feature).',
)
@click.option(
    "--asset-id",
    type=int,
    required=False,
    help="ID of an asset - forecasts will be gotten for its location. If present, --location will be ignored.",
)
@click.option(
    "--store-in-db/--store-as-json-files",
    default=True,
    help="Store forecasts in the database, or simply save as json files (defaults to database).",
)
@click.option(
    "--num_cells",
    type=int,
    default=1,
    help="Number of cells on the grid. Only used if a region of interest has been mapped in the location parameter. Defaults to 1.",
)
@click.option(
    "--method",
    default="hex",
    type=click.Choice(["hex", "square"]),
    help="Grid creation method. Only used if a region of interest has been mapped in the location parameter.",
)
@click.option(
    "--region",
    type=str,
    default="",
    help="Name of the region (will create sub-folder if you store json files).",
)
@task_with_status_report("get-weather-forecasts")
def collect_weather_data(location, asset_id, store_in_db, num_cells, method, region):
    """
    Collect weather forecasts from the Weather Provider API.
    This will be done for one or more locations, for which we first identify relevant weather stations.

    This function can get weather data for one location or for several locations within
    a geometrical grid (See the --location parameter).
    """

    api_key = str(
        current_app.config.get(
            "WEATHERAPI_KEY", current_app.config.get("OPENWEATHERMAP_API_KEY", "")
        )
    )
    if api_key == "":
        raise Exception("[FLEXMEASURES-WEATHER] Setting WEATHERAPI_KEY not available.")
    if asset_id is not None:
        locations = [get_location_by_asset_id(asset_id)]
    elif location is not None:
        locations = get_locations(location, num_cells, method)
    else:
        raise Warning(
            "[FLEXMEASURES-WEATHER] Pass either location or asset-id to get weather forecasts."
        )

    # Save the results
    if store_in_db:
        save_forecasts_in_db(api_key, locations)
    else:
        save_forecasts_as_json(
            api_key, locations, data_path=make_file_path(current_app, region)
        )
