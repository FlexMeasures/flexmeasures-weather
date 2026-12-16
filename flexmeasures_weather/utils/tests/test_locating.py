import pytest

from flexmeasures_weather.utils.locating import get_location_by_asset_id


def test_unknown_asset_id_is_reported(fresh_db):
    with pytest.raises(Exception, match="No asset found for the given asset id 999"):
        get_location_by_asset_id(999)
