"""Minimal Strava API client: OAuth and reading activities.

Every Trailbook user registers their own API application at https://www.strava.com/settings/api,
so the client ID and secret come from the setup wizard, never from the code.
"""

import json
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import httpx

AUTHORIZE_URL = "https://www.strava.com/oauth/authorize"
TOKEN_URL = "https://www.strava.com/oauth/token"
DEAUTHORIZE_URL = "https://www.strava.com/oauth/deauthorize"
API_URL = "https://www.strava.com/api/v3"
SCOPE = "read,activity:read_all"
PAGE_SIZE = 200  # maximum allowed by the API


class StravaError(Exception):
    """The API returned an error Trailbook cannot recover from by itself."""


class AppInactive(StravaError):
    """HTTP 403 "Application Status Inactive": since July 2026 Strava requires the owner of an API
    application to have a paid Strava subscription; without it OAuth works but data requests fail."""


class Unauthorized(StravaError):
    """HTTP 401: access was revoked on strava.com or the token is no longer valid."""


class RateLimited(StravaError):
    """HTTP 429. ``retry_at`` is the UNIX time when the next 15-minute window starts."""

    def __init__(self, retry_at: float):
        super().__init__(f"Strava rate limit reached, retry at {retry_at:.0f}")
        self.retry_at = retry_at


def next_window(now: float | None = None) -> float:
    """Strava's 15-minute limits reset at :00, :15, :30 and :45 (UTC)."""
    now = time.time() if now is None else now
    return (int(now // 900) + 1) * 900 + 5


class StravaClient:
    def __init__(self, client_id: str, client_secret: str, http: httpx.Client | None = None):
        self.client_id = client_id
        self.client_secret = client_secret
        self.http = http or httpx.Client(timeout=30)

    def authorize_url(self, redirect_uri: str, state: str) -> str:
        query = {
            "client_id": self.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "approval_prompt": "auto",
            "scope": SCOPE,
            "state": state,
        }
        return f"{AUTHORIZE_URL}?{urlencode(query)}"

    def _token(self, **params: str) -> dict[str, Any]:
        response = self.http.post(
            TOKEN_URL, data={"client_id": self.client_id, "client_secret": self.client_secret, **params}
        )
        if response.status_code != 200:
            raise StravaError(f"Token request failed ({response.status_code}): {response.text[:200]}")
        return response.json()

    def exchange_code(self, code: str) -> dict[str, Any]:
        """Returns access_token, refresh_token, expires_at and athlete."""
        return self._token(code=code, grant_type="authorization_code")

    def refresh(self, refresh_token: str) -> dict[str, Any]:
        return self._token(refresh_token=refresh_token, grant_type="refresh_token")

    def deauthorize(self, access_token: str) -> None:
        self.http.post(DEAUTHORIZE_URL, data={"access_token": access_token})

    def list_activities(self, access_token: str, after: int = 0, page: int = 1) -> list[dict[str, Any]]:
        response = self.http.get(
            f"{API_URL}/athlete/activities",
            params={"after": after, "page": page, "per_page": PAGE_SIZE},
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if response.status_code == 429:
            raise RateLimited(next_window())
        if response.status_code == 403 and "Inactive" in response.text:
            raise AppInactive("Strava API application is inactive (owner has no Strava subscription)")
        if response.status_code == 401:
            raise Unauthorized("Strava rejected the access token")
        if response.status_code != 200:
            raise StravaError(f"Activities request failed ({response.status_code}): {response.text[:200]}")
        return response.json()


def to_activity(item: dict[str, Any]) -> dict[str, Any]:
    """Map a Strava SummaryActivity to a row of the ``activities`` table."""
    return {
        "id": item["id"],
        "name": item.get("name") or "",
        "sport_type": item.get("sport_type") or item.get("type") or "Workout",
        "start_date": item["start_date"],
        "start_date_local": item["start_date_local"].rstrip("Z"),
        "distance": float(item.get("distance") or 0),
        "moving_time": int(item.get("moving_time") or 0),
        "elapsed_time": int(item.get("elapsed_time") or 0),
        "elevation_gain": float(item.get("total_elevation_gain") or 0),
        "average_speed": item.get("average_speed"),
        "average_heartrate": item.get("average_heartrate"),
        "max_heartrate": item.get("max_heartrate"),
        "summary_polyline": (item.get("map") or {}).get("summary_polyline"),
        "gear_id": item.get("gear_id"),
        "source": "strava",
        "raw": json.dumps(item, separators=(",", ":")),
    }


def epoch(iso_utc: str) -> int:
    return int(datetime.fromisoformat(iso_utc.replace("Z", "+00:00")).astimezone(UTC).timestamp())
