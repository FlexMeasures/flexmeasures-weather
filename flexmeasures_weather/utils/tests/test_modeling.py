from types import SimpleNamespace

import pytest

from flexmeasures import Asset
from flexmeasures.data.models.generic_assets import GenericAsset, GenericAssetType

import flexmeasures_weather.utils.modeling as modeling
from flexmeasures_weather import DEFAULT_DATA_SOURCE_NAME, DEFAULT_WEATHER_STATION_NAME
from flexmeasures_weather.utils.modeling import (
    FM_SUPPORTS_ACCOUNT_LINKED_SOURCES,
    SOURCE_TYPE,
    get_or_create_owm_data_source,
    get_or_create_owm_data_source_for_derived_data,
    get_or_create_weather_account,
    get_or_create_weather_station,
    get_or_create_weather_station_type,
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


def add_site_at(db, latitude: float, longitude: float) -> GenericAsset:
    site_type = GenericAssetType(name="building")
    site = GenericAsset(
        name="Site",
        generic_asset_type=site_type,
        latitude=latitude,
        longitude=longitude,
    )
    db.session.add_all([site_type, site])
    db.session.flush()
    return site


def test_weather_station_ignores_other_asset_at_same_location(fresh_db):
    """Another asset at the same location is not mistaken for the weather station."""
    site = add_site_at(fresh_db, 52, 5)

    weather_station = get_or_create_weather_station(52, 5)

    assert weather_station.id != site.id
    assert weather_station.generic_asset_type == get_or_create_weather_station_type()


def test_existing_weather_station_found_next_to_other_asset(fresh_db):
    """An existing weather station is found, even if another asset shares its location."""
    add_site_at(fresh_db, 52, 5)
    existing_station = GenericAsset(
        name=DEFAULT_WEATHER_STATION_NAME,
        generic_asset_type=get_or_create_weather_station_type(),
        latitude=52,
        longitude=5,
    )
    fresh_db.session.add(existing_station)
    fresh_db.session.flush()

    weather_station = get_or_create_weather_station(52, 5)

    assert weather_station.id == existing_station.id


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
