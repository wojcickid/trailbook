import time
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from trailbook.app import create_app
from trailbook.config import Config
from trailbook.strava import RateLimited

CLIENT_ID = "12345"
CLIENT_SECRET = "a" * 40


def strava_activity(i: int, days_ago: float, km: float = 10.0, sport: str = "Run") -> dict[str, Any]:
    start = datetime.now(UTC) - timedelta(days=days_ago)
    return {
        "id": 1000 + i,
        "name": f"Run {i}",
        "sport_type": sport,
        "start_date": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        # the machine's local time, the same clock date.today() uses: no day (or year) apart at midnight
        "start_date_local": start.astimezone().strftime("%Y-%m-%dT%H:%M:%SZ"),
        "distance": km * 1000,
        "moving_time": int(km * 330),
        "elapsed_time": int(km * 340),
        "total_elevation_gain": 50.0,
        "average_speed": 3.0,
        "average_heartrate": 150.0,
        "max_heartrate": 170.0,
        "map": {"summary_polyline": "abc"},
    }


class FakeStrava:
    """Stands in for StravaClient: records calls, serves activities in pages of ``page_size``."""

    activities: list[dict[str, Any]] = []
    page_size = 3
    rate_limit_once = False
    calls: list[tuple] = []

    def __init__(self, client_id: str, client_secret: str):
        self.client_id, self.client_secret = client_id, client_secret

    def authorize_url(self, redirect_uri: str, state: str) -> str:
        return f"https://strava.test/authorize?redirect_uri={redirect_uri}&state={state}"

    def exchange_code(self, code: str) -> dict[str, Any]:
        FakeStrava.calls.append(("exchange", code))
        return {
            "access_token": "acc",
            "refresh_token": "ref",
            "expires_at": time.time() + 21600,
            "athlete": {"id": 7, "firstname": "Ada", "lastname": "Runner"},
        }

    def refresh(self, refresh_token: str) -> dict[str, Any]:
        FakeStrava.calls.append(("refresh", refresh_token))
        return {"access_token": "acc2", "refresh_token": "ref2", "expires_at": time.time() + 21600}

    def deauthorize(self, access_token: str) -> None:
        FakeStrava.calls.append(("deauthorize", access_token))

    def list_activities(self, access_token: str, after: int = 0, page: int = 1) -> list[dict[str, Any]]:
        FakeStrava.calls.append(("list", access_token, after, page))
        if FakeStrava.rate_limit_once:
            FakeStrava.rate_limit_once = False
            raise RateLimited(time.time() + 0.05)
        newer = [
            a
            for a in FakeStrava.activities
            if datetime.fromisoformat(a["start_date"].replace("Z", "+00:00")).timestamp() > after
        ]
        start = (page - 1) * FakeStrava.page_size
        return newer[start : start + FakeStrava.page_size]


@pytest.fixture
def fake_strava():
    FakeStrava.activities = [strava_activity(i, days_ago=30 - i) for i in range(7)]
    FakeStrava.rate_limit_once = False
    FakeStrava.calls = []
    return FakeStrava


@pytest.fixture
def make_app(tmp_path, fake_strava):
    def factory(demo: bool = False):
        config = Config(data_dir=tmp_path, public_url=None, sync_interval=3600, demo=demo)
        return create_app(config, client_factory=fake_strava)

    return factory


@pytest.fixture
def client(make_app):
    # no "with": the background sync thread is not started; tests call run_once() directly
    return TestClient(make_app(), follow_redirects=False)
