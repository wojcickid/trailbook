"""Reads route files from an imported Strava archive in the background.

A full archive has thousands of activity files; parsing them all takes minutes, far longer than an
upload request should take. The ZIP is kept in the data directory until every file is processed, so the
job also resumes after a restart.
"""

import json
import logging
import threading
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from . import tracks
from .db import Database

log = logging.getLogger("trailbook.tracks")
BATCH = 100


@dataclass
class TrackState:
    running: bool = False
    done: int = 0  # files processed in the current job
    total: int = 0  # files to process in the current job
    found: int = 0  # routes saved in the current job


class TrackImporter:
    def __init__(self, db: Database, data_dir: Path):
        self.db = db
        self.zip_path = data_dir / "tracks-pending.zip"
        self.list_path = data_dir / "tracks-pending.json"
        self.state = TrackState()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def status(self) -> dict[str, Any]:
        return asdict(self.state)

    def queue(self, upload: Path, files: dict[int, str]) -> None:
        """Take over an uploaded ZIP and read the route files of ``files`` (activity id → file name)."""
        self.stop()
        upload.replace(self.zip_path)
        self.list_path.write_text(json.dumps({str(k): v for k, v in files.items()}))
        self.start()

    def resume(self) -> None:
        if self.zip_path.exists() and self.list_path.exists():
            self.start()

    def start(self) -> None:
        self._stop.clear()
        self.state = TrackState(running=True)
        self._thread = threading.Thread(target=self.run, name="trailbook-tracks", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop a running job (e.g. a new import or a reset); its leftover files are removed."""
        if self._thread and self._thread.is_alive():
            self._stop.set()
            self._thread.join(timeout=30)
        self._thread = None
        self.state.running = False

    def discard(self) -> None:
        self.stop()
        self.zip_path.unlink(missing_ok=True)
        self.list_path.unlink(missing_ok=True)

    def run(self) -> None:
        try:
            files = {int(k): v for k, v in json.loads(self.list_path.read_text()).items()}
            have = self.db.ids_with_polyline()
            todo = {i: f for i, f in files.items() if f and i not in have}
            self.state.total = len(todo)
            batch: list[tuple[str, int]] = []
            with zipfile.ZipFile(self.zip_path) as archive:
                members = {n: n for n in archive.namelist()}
                by_base = {n.rsplit("/", 1)[-1]: n for n in members}
                for activity_id, name in todo.items():
                    if self._stop.is_set():
                        return
                    member = members.get(name) or by_base.get(name.rsplit("/", 1)[-1])
                    if member:
                        try:
                            line = tracks.polyline_from_file(member, tracks.read_member(archive, member))
                        except tracks.TrackError as exc:
                            log.info("Skipping route: %s", exc)
                            line = None
                        if line:
                            batch.append((line, activity_id))
                            self.state.found += 1
                    self.state.done += 1
                    if len(batch) >= BATCH:
                        self.db.set_polylines(batch)
                        batch.clear()
            self.db.set_polylines(batch)
            self.zip_path.unlink(missing_ok=True)
            self.list_path.unlink(missing_ok=True)
        except zipfile.BadZipFile:  # it will not get better: not tried again at every start
            log.exception("Reading routes failed: the archive is broken")
            self.zip_path.unlink(missing_ok=True)
            self.list_path.unlink(missing_ok=True)
        except Exception:  # a broken archive must not take the app down; the job just ends
            log.exception("Reading routes failed")
        finally:
            self.state.running = False
