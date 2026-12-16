from types import SimpleNamespace

import pytest

from flexmeasures import Asset
from flexmeasures.data.models.generic_assets import GenericAssetType

import flexmeasures_weather.utils.modeling as modeling
from flexmeasures_weather import DEFAULT_DATA_SOURCE_NAME, DEFAULT_WEATHER_STATION_NAME
from flexmeasures_weather.utils.modeling import (
    FM_SUPPORTS_ACCOUNT_LINKED_SOURCES,
    SOURCE_TYPE,
    get_or_create_owm_data_source,
    get_or_create_owm_data_source_for_derived_data,
    get_or_create_weather_account,
    get_or_create_weather_station,
    get_weather_station_by_asset_id,
)


def test_creating_two_weather_stations(fresh_db):
    first = get_or_create_weather_station(50, 40)
    second = get_or_create_weather_station(40, 50)
    fresh_db.session.flush()
    assert first.name == DEFAULT_WEATHER_STATION_NAME
    assert second.name == f"{DEFAULT_WEATHER_STATION_NAME}-1"
    assert get_or_create_weather_station(50, 40) == first


def test_station_name_skips_existing_public_assets(app, fresh_db, monkeypatch):
    monkeypatch.setitem(app.config, "WEATHER_STATION_NAME", "x" * 80)
    existing = Asset(
        name="x" * 78 + "-1", generic_asset_type=GenericAssetType(name="site")
    )
    fresh_db.session.add(existing)
    first = get_or_create_weather_station(50, 40)
    second = get_or_create_weather_station(40, 50)
    fresh_db.session.flush()
    assert first.name == "x" * 80
    assert second.name == "x" * 78 + "-2"


def test_weather_station_found_by_its_own_asset_id(fresh_db):
    # Create other assets first, so the station's id differs from its type's id
    building = GenericAssetType(name="building")
    fresh_db.session.add_all(
        [Asset(name=f"Site {i}", generic_asset_type=building) for i in range(2)]
    )
    station = get_or_create_weather_station(52, 5)
    fresh_db.session.flush()
    assert station.id != station.generic_asset_type_id

    assert get_weather_station_by_asset_id(station.id) == station


def test_asset_id_of_other_asset_is_rejected(fresh_db):
    site = Asset(
        name="Site",
        generic_asset_type=GenericAssetType(name="building"),
        latitude=52,
        longitude=5,
    )
    fresh_db.session.add(site)
    fresh_db.session.flush()

    with pytest.raises(Exception, match="is not a weather station"):
        get_weather_station_by_asset_id(site.id)


# The version-branch tests below still use monkeypatching to isolate source
# creation side effects without requiring multiple FlexMeasures installs.
@pytest.mark.skipif(
    not FM_SUPPORTS_ACCOUNT_LINKED_SOURCES,
    reason="Weather source accounts are only supported on FlexMeasures >= 0.32.",
)
def test_get_or_create_weather_account(fresh_db):
    weather_account = get_or_create_weather_account()

    assert weather_account.name == DEFAULT_DATA_SOURCE_NAME
    assert (
        modeling.Account.query.filter(
            modeling.Account.name == weather_account.name
        ).count()
        == 1
    )


@pytest.mark.skipif(
    not FM_SUPPORTS_ACCOUNT_LINKED_SOURCES,
    reason="Account-linked weather sources are only supported on FlexMeasures >= 0.32.",
)
def test_get_or_create_owm_data_source_registers_weather_source_on_weather_account(
    fresh_db,
):
    data_source = get_or_create_owm_data_source()

    assert data_source.type == SOURCE_TYPE
    assert data_source.account is not None
    assert data_source.account.name == data_source.name


@pytest.mark.skipif(
    not FM_SUPPORTS_ACCOUNT_LINKED_SOURCES,
    reason="Account-linked weather sources are only supported on FlexMeasures >= 0.32.",
)
def test_get_or_create_owm_data_source_for_derived_data_uses_weather_account(fresh_db):
    derived_data_source = get_or_create_owm_data_source_for_derived_data()

    assert derived_data_source.type == SOURCE_TYPE
    assert derived_data_source.account is not None
    assert derived_data_source.account.name == DEFAULT_DATA_SOURCE_NAME


@pytest.mark.skipif(
    not FM_SUPPORTS_ACCOUNT_LINKED_SOURCES,
    reason="Account-linked weather sources are only supported on FlexMeasures >= 0.32.",
)
def test_get_or_create_owm_data_source_passes_weather_account_when_supported(
    fresh_db, monkeypatch
):
    captured_kwargs = {}

    def fake_get_or_create_source(source, source_type, account, flush):
        captured_kwargs.update(
            dict(
                source=source,
                source_type=source_type,
                account=account,
                flush=flush,
            )
        )
        return SimpleNamespace(type=source_type, account=account)

    monkeypatch.setattr(
        "flexmeasures_weather.utils.modeling.get_or_create_source",
        fake_get_or_create_source,
    )

    data_source = get_or_create_owm_data_source()

    assert data_source.type == SOURCE_TYPE
    assert captured_kwargs["account"].name == DEFAULT_DATA_SOURCE_NAME


@pytest.mark.skipif(
    not FM_SUPPORTS_ACCOUNT_LINKED_SOURCES,
    reason="Account-linked weather sources are only supported on FlexMeasures >= 0.32.",
)
def test_get_or_create_owm_derived_data_source_passes_weather_account_when_supported(
    fresh_db, monkeypatch
):
    captured_kwargs = {}

    def fake_get_or_create_source(source, source_type, account, flush):
        captured_kwargs.update(
            dict(
                source=source,
                source_type=source_type,
                account=account,
                flush=flush,
            )
        )
        return SimpleNamespace(type=source_type, account=account)

    monkeypatch.setattr(
        "flexmeasures_weather.utils.modeling.get_or_create_source",
        fake_get_or_create_source,
    )

    data_source = get_or_create_owm_data_source_for_derived_data()

    assert data_source.type == SOURCE_TYPE
    assert captured_kwargs["account"].name == DEFAULT_DATA_SOURCE_NAME


@pytest.mark.skipif(
    FM_SUPPORTS_ACCOUNT_LINKED_SOURCES,
    reason="Legacy source creation without accounts is only used on FlexMeasures < 0.32.",
)
def test_get_or_create_owm_data_source_omits_account_when_not_supported(monkeypatch):
    captured_kwargs = {}

    def fake_get_or_create_source(source, source_type, flush):
        captured_kwargs.update(
            dict(
                source=source,
                source_type=source_type,
                flush=flush,
            )
        )
        return SimpleNamespace(type=source_type, name=source)

    monkeypatch.setattr(
        "flexmeasures_weather.utils.modeling.get_or_create_source",
        fake_get_or_create_source,
    )

    data_source = get_or_create_owm_data_source()

    assert data_source.type == SOURCE_TYPE
    assert captured_kwargs == {
        "source": DEFAULT_DATA_SOURCE_NAME,
        "source_type": SOURCE_TYPE,
        "flush": False,
    }


@pytest.mark.skipif(
    FM_SUPPORTS_ACCOUNT_LINKED_SOURCES,
    reason="Legacy source creation without accounts is only used on FlexMeasures < 0.32.",
)
def test_get_or_create_owm_derived_data_source_omits_account_when_not_supported(
    monkeypatch,
):
    captured_kwargs = {}

    def fake_get_or_create_source(source, source_type, flush):
        captured_kwargs.update(
            dict(
                source=source,
                source_type=source_type,
                flush=flush,
            )
        )
        return SimpleNamespace(type=source_type, name=source)

    monkeypatch.setattr(
        "flexmeasures_weather.utils.modeling.get_or_create_source",
        fake_get_or_create_source,
    )

    data_source = get_or_create_owm_data_source_for_derived_data()

    assert data_source.type == SOURCE_TYPE
    assert captured_kwargs == {
        "source": f"FlexMeasures {DEFAULT_DATA_SOURCE_NAME}",
        "source_type": SOURCE_TYPE,
        "flush": False,
    }
