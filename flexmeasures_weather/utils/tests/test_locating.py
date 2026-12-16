import pytest
from flexmeasures.data.models.generic_assets import GenericAsset

from flexmeasures_weather.utils.locating import get_location_by_asset_id
from flexmeasures_weather.utils.modeling import get_or_create_weather_station_type


def test_unknown_asset_id_is_reported(fresh_db):
    with pytest.raises(Exception, match="No asset found for the given asset id 999"):
        get_location_by_asset_id(999)


def test_weather_station_without_location_is_reported(fresh_db):
    station = GenericAsset(
        name="weather station",
        generic_asset_type=get_or_create_weather_station_type(),
    )
    fresh_db.session.add(station)
    fresh_db.session.flush()

    with pytest.raises(Exception, match="is missing location information"):
        get_location_by_asset_id(station.id)
