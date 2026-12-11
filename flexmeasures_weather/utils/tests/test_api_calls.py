"""
Tests that the weather APIs are called over HTTPS, and that a failed request raises an error without the API key in it.

Both APIs get the key as a query parameter, and requests puts the full URL into the error it raises when a request cannot be sent,
which ends up in logs, in the error an automation run records, and in the job's stored traceback.
Only the HTTP call is replaced here.
"""

import traceback

import pytest
import requests
from flask import Flask

from flexmeasures_weather.utils import weather
from flexmeasures_weather.utils.weather import call_openweatherapi, call_weatherapi

API_KEY = "0a1b2c3d4e5f-secret-weather-key"
LOCATION = (52.0867, 5.088)


@pytest.fixture(autouse=True)
def app_context():
    with Flask("test").app_context():
        yield


def unreachable(url, *args, **kwargs):
    """What requests raises when the API cannot be reached, with the URL (and so the key) in its message."""
    path = url.split("/", 3)[3]
    raise requests.ConnectionError(
        f"HTTPSConnectionPool(host='api.example.com', port=443): Max retries exceeded with url: /{path}"
    )


@pytest.mark.parametrize("call", [call_openweatherapi, call_weatherapi])
@pytest.mark.parametrize(
    "error_type", [requests.ConnectionError, requests.Timeout, requests.HTTPError]
)
def test_failed_request_error_holds_no_key(monkeypatch, call, error_type):
    """The error keeps its type, so callers can still catch it, but neither its message nor its traceback holds the key."""

    def fail(url, *args, **kwargs):
        try:
            unreachable(url)
        except requests.ConnectionError as exc:
            raise error_type(str(exc))

    monkeypatch.setattr(weather.requests, "get", fail)

    with pytest.raises(error_type) as exc_info:
        call(API_KEY, LOCATION)

    assert API_KEY not in str(exc_info.value)
    assert "***" in str(exc_info.value)
    assert API_KEY not in "".join(traceback.format_exception(exc_info.value))


@pytest.mark.parametrize("call", [call_openweatherapi, call_weatherapi])
def test_calls_use_https(monkeypatch, call):
    """The key travels in the URL, so it must only travel encrypted."""
    urls = []

    def record(url, *args, **kwargs):
        urls.append(url)
        raise requests.ConnectionError("stop here")

    monkeypatch.setattr(weather.requests, "get", record)

    with pytest.raises(requests.ConnectionError):
        call(API_KEY, LOCATION)

    assert len(urls) == 1 and urls[0].startswith("https://")
