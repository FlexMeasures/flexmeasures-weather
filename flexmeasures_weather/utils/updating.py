"""Bring weather sensors that were registered earlier in line with the current sensor specs."""

from __future__ import annotations

from datetime import timedelta

from flexmeasures import Sensor
from flexmeasures.data import db
from flexmeasures.data.models.audit_log import AssetAuditLog
from flexmeasures.data.models.time_series import TimedBelief
from sqlalchemy import text, update
from timely_beliefs.beliefs.materialized_views import (
    get_most_recent_beliefs_mview,
    refresh_mview_ddl,
)

from ..sensor_specs import INSTANTANEOUS, interpolation_attributes, smoothing_attributes
from .weather import get_supported_sensor_spec


def has_own_settings(sensor: Sensor) -> bool:
    """Tell whether the sensor (or its asset) says how its values relate to their hour, or how to interpolate them."""
    return any(sensor.has_attribute(key) for key in interpolation_attributes)


def is_for_a_moment(sensor: Sensor) -> bool:
    """Tell whether the values we record on this weather sensor stand for a moment, rather than for an hour."""
    spec = get_supported_sensor_spec(sensor.name)
    return spec is not None and spec["event_resolution"] == INSTANTANEOUS


def smooth_hourly_sensor(sensor: Sensor):
    """Let FlexMeasures forecast with a smooth curve through the sensor's hourly averages."""
    sensor.attributes = {**(sensor.attributes or {}), **smoothing_attributes}
    AssetAuditLog.add_record(
        sensor.generic_asset,
        f"Set attribute 'interpolate' of sensor '{sensor.name}': {sensor.id} to '{smoothing_attributes['interpolate']}'",
    )


def make_instantaneous(sensor: Sensor) -> int:
    """Give a sensor a resolution of zero, keeping the start, value and recording time of each of its beliefs.

    Beliefs are stored with a horizon: how long before some reference time they were recorded.
    For most sensors, that reference is the end of the event, which now moves to its start.
    So the horizons decrease by the old resolution, or the recording times would shift.

    Does not commit, so that a failure leaves the sensor and its beliefs as they were.

    :returns: the number of beliefs of the sensor whose horizon was updated.
    """
    old_resolution = sensor.event_resolution
    number_of_updated_beliefs = 0
    # Other references, such as a gate closure, do not depend on the resolution.
    if sensor.knowledge_horizon_fnc == "ex_post":
        # The horizon is part of the primary key, which Postgres checks row by row:
        # an updated row may clash with a forecast of the same event that was recorded an hour apart, and is yet to be updated.
        # So first move all rows out of the way.
        out_of_the_way = timedelta(days=365_000)
        for change in (out_of_the_way, -out_of_the_way - old_resolution):
            result = db.session.execute(
                update(TimedBelief)
                .where(TimedBelief.sensor_id == sensor.id)
                .values(belief_horizon=TimedBelief.belief_horizon + change)
                .execution_options(synchronize_session=False)
            )
            number_of_updated_beliefs = result.rowcount
    sensor.event_resolution = INSTANTANEOUS
    AssetAuditLog.add_record(
        sensor.generic_asset,
        f"Set resolution of sensor '{sensor.name}': {sensor.id} to {INSTANTANEOUS} from {old_resolution}",
    )
    return number_of_updated_beliefs


def refresh_most_recent_beliefs():
    """Refresh the view with the horizons of the most recent beliefs, if this server uses one, as it cannot find beliefs whose horizon changed."""
    if get_most_recent_beliefs_mview(db.session) is not None:
        db.session.execute(text(refresh_mview_ddl()))
