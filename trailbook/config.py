"""Runtime configuration from environment variables (all optional)."""

import os
from dataclasses import dataclass
from pathlib import Path


def _flag(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Config:
    data_dir: Path
    public_url: str | None
    sync_interval: int
    demo: bool
    name: str = "Trailbook"  # what this instance calls itself in the page (title, logo, welcome)
    map_tiles: str = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
    map_attribution: str = (
        '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
    )
    # host names the server answers to (protection against DNS rebinding); empty = any
    allowed_hosts: tuple[str, ...] = ()

    @property
    def db_path(self) -> Path:
        return self.data_dir / "trailbook.db"

    @classmethod
    def from_env(cls) -> "Config":
        public_url = os.environ.get("TRAILBOOK_PUBLIC_URL", "").strip().rstrip("/") or None
        return cls(
            data_dir=Path(os.environ.get("TRAILBOOK_DATA_DIR", "data")),
            public_url=public_url,
            sync_interval=max(300, int(os.environ.get("TRAILBOOK_SYNC_INTERVAL", "3600"))),
            demo=_flag("TRAILBOOK_DEMO"),
            name=os.environ.get("TRAILBOOK_NAME", "").strip()[:40] or cls.name,
            map_tiles=os.environ.get("TRAILBOOK_MAP_TILES", "").strip() or cls.map_tiles,
            map_attribution=os.environ.get("TRAILBOOK_MAP_ATTRIBUTION", "").strip() or cls.map_attribution,
            allowed_hosts=tuple(
                host.strip().lower()
                for host in os.environ.get("TRAILBOOK_ALLOWED_HOSTS", "").split(",")
                if host.strip()
            ),
        )
