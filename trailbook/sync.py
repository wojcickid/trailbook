"""Background synchronisation of activities from Strava into SQLite."""

import logging
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any

from .db import Database
from .strava import AppInactive, RateLimited, StravaClient, StravaError, Unauthorized, epoch, to_activity

log = logging.getLogger("trailbook.sync")

TOKEN_KEYS = ("strava_token",)


@dataclass
class SyncState:
    running: bool = False
    fetched: int = 0  # activities saved during the current/last run
    waiting_until: float = 0  # UNIX time, when paused by the rate limit
    error: str | None = None
    error_code: str | None = None  # "inactive", "unauthorized" or None (generic); the UI translates it
    last_success: float = 0


class Syncer:
    """Fetches new activities on demand and every ``interval`` seconds."""

    def __init__(self, db: Database, interval: int, client_factory=StravaClient):
        self.db = db
        self.interval = interval
        self.client_factory = client_factory
        self.state = SyncState(last_success=db.get("last_sync", 0))
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # --- public API ---------------------------------------------------------------------------

    def status(self) -> dict[str, Any]:
        return asdict(self.state)

    def forget(self) -> None:
        """Clear the state after disconnecting, so old errors do not show up next to imported data."""
        self.state = SyncState()

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, name="trailbook-sync", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    def trigger(self) -> None:
        self._wake.set()

    def client(self) -> StravaClient | None:
        app = self.db.get("strava_app")
        return self.client_factory(app["client_id"], app["client_secret"]) if app else None

    def access_token(self, client: StravaClient) -> str:
        """Current access token, refreshed (and stored) when it expires within a minute."""
        token = self.db.get("strava_token")
        if not token:
            raise StravaError("Not connected to Strava")
        if token["expires_at"] < time.time() + 60:
            fresh = client.refresh(token["refresh_token"])
            token.update({k: fresh[k] for k in ("access_token", "refresh_token", "expires_at")})
            self.db.set("strava_token", token)
        return token["access_token"]

    def run_once(self) -> None:
        """Fetch everything newer than the latest stored activity. Safe to call repeatedly."""
        if not self._lock.acquire(blocking=False):
            return
        try:
            client = self.client()
            if client is None or not self.db.get("strava_token"):
                return
            self.state.running, self.state.fetched = True, 0
            self.state.error = self.state.error_code = None
            latest = self.db.latest_start()
            # one hour of overlap: activities edited or uploaded late are picked up again (upsert)
            after = max(0, epoch(latest) - 3600) if latest else 0
            page = 1
            while not self._stop.is_set():
                try:
                    items = client.list_activities(self.access_token(client), after=after, page=page)
                except RateLimited as limit:
                    self.state.waiting_until = limit.retry_at
                    log.info("Rate limited, waiting until %s", time.ctime(limit.retry_at))
                    if self._stop.wait(max(1, limit.retry_at - time.time())):
                        return
                    self.state.waiting_until = 0
                    continue
                if not items:
                    break
                self.state.fetched += self.db.upsert_activities(to_activity(i) for i in items)
                page += 1
            self.state.last_success = time.time()
            self.db.set("last_sync", self.state.last_success)
        except StravaError as error:
            log.warning("Sync failed: %s", error)
            self.state.error = str(error)
            if isinstance(error, AppInactive):
                self.state.error_code = "inactive"
            elif isinstance(error, Unauthorized):
                self.state.error_code = "unauthorized"
        except Exception as error:  # network errors and the like: report, retry next round
            log.exception("Sync failed")
            self.state.error = f"{type(error).__name__}: {error}"
        finally:
            self.state.running = False
            self._lock.release()

    # --- background loop ----------------------------------------------------------------------

    def _loop(self) -> None:
        while not self._stop.is_set():
            self.run_once()
            self._wake.wait(self.interval)
            self._wake.clear()
