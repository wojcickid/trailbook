import httpx
import pytest

from tests.conftest import strava_activity
from trailbook.strava import RateLimited, StravaClient, StravaError, next_window, to_activity


def client_with(handler) -> StravaClient:
    return StravaClient("1", "s" * 40, http=httpx.Client(transport=httpx.MockTransport(handler)))


def test_authorize_url_contains_scope_and_state():
    url = StravaClient("42", "x").authorize_url("http://localhost:8090/auth/strava/callback", "st4te")
    assert url.startswith("https://www.strava.com/oauth/authorize?")
    assert "client_id=42" in url and "state=st4te" in url and "activity%3Aread_all" in url


def test_list_activities_sends_token_and_paging():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers["Authorization"]
        seen["params"] = dict(request.url.params)
        return httpx.Response(200, json=[])

    client_with(handler).list_activities("tok", after=100, page=3)
    assert seen["auth"] == "Bearer tok"
    assert seen["params"] == {"after": "100", "page": "3", "per_page": "200"}


def test_rate_limit_raises_with_next_window():
    with pytest.raises(RateLimited) as err:
        client_with(lambda r: httpx.Response(429, json={})).list_activities("tok")
    assert err.value.retry_at > 0


def test_token_error_is_reported():
    with pytest.raises(StravaError):
        client_with(lambda r: httpx.Response(400, json={"message": "Bad Request"})).exchange_code("x")


def test_next_window_is_next_quarter_hour():
    assert next_window(900 * 10 + 1) == 900 * 11 + 5


def test_to_activity_maps_fields():
    row = to_activity(strava_activity(1, days_ago=1, km=5))
    assert row["distance"] == 5000 and row["elevation_gain"] == 50
    assert row["summary_polyline"] == "abc" and row["source"] == "strava"
    assert not row["start_date_local"].endswith("Z")
