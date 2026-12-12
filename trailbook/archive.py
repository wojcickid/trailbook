"""Import of the Strava data export: the free alternative to the API.

Anyone can request it at strava.com: Settings → My Account → Download or Delete Your Account →
Request Your Archive. Strava e-mails a ZIP with ``activities.csv`` (one row per activity) and the
activity files. Trailbook reads ``activities.csv`` from the ZIP, or the CSV uploaded on its own.

Quirks of the file handled here:
- some column names appear twice ("Elapsed Time", "Distance"); the second "Distance" is in metres,
  the first one in the athlete's display units;
- "Activity Date" is UTC and written like "Sep 28, 2024, 7:01:23 AM"; the local time is computed
  with the time zone of the person importing;
- "Activity Type" uses display names ("Trail Run", "Weight Training") instead of API sport types.
"""

import csv
import io
import json
import re
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import sports

SOURCE = "archive"
REQUIRED = ("Activity ID", "Activity Date", "Activity Type")


# activities.csv: about 1.5 KB a row, so 64 MB is some 40 000 activities
MAX_CSV = 64 * 1024**2


class ArchiveError(Exception):
    """The file is not a Strava export Trailbook understands. ``detail`` helps to adapt the parser."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# --- activity types ----------------------------------------------------------------------------

_KNOWN_TYPES = (
    *[t for types in sports.GROUPS.values() for t in types],
    "Workout",
    "WeightTraining",
    "Yoga",
    "Pilates",
    "Crossfit",
    "HighIntensityIntervalTraining",
    "Elliptical",
    "StairStepper",
    "AlpineSki",
    "BackcountrySki",
    "NordicSki",
    "Snowboard",
    "Snowshoe",
    "IceSkate",
    "InlineSkate",
    "RollerSki",
    "Rowing",
    "VirtualRow",
    "Kayaking",
    "Canoeing",
    "StandUpPaddling",
    "Surfing",
    "Kitesurf",
    "Windsurf",
    "Sail",
    "RockClimbing",
    "Golf",
    "Soccer",
    "Tennis",
    "Pickleball",
    "Badminton",
    "TableTennis",
    "Squash",
    "Racquetball",
    "Skateboard",
    "Wheelchair",
)
_BY_KEY = {t.lower(): t for t in _KNOWN_TYPES} | {
    "rockclimb": "RockClimbing",
    "hiit": "HighIntensityIntervalTraining",
}


def sport_type(display_name: str) -> str:
    """'Trail Run' → 'TrailRun', 'E-Bike Ride' → 'EBikeRide'; unknown names become CamelCase."""
    key = re.sub(r"[^a-z]", "", display_name.lower())
    if key in _BY_KEY:
        return _BY_KEY[key]
    words = re.findall(r"[A-Za-z]+", display_name)
    return "".join(w[:1].upper() + w[1:] for w in words) or "Workout"


# --- dates and numbers -------------------------------------------------------------------------

_MONTHS = {
    m: i
    for i, m in enumerate(
        ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
    )
}
_MONTHS |= {
    "sty": 1,
    "lut": 2,
    "kwi": 4,
    "maj": 5,
    "cze": 6,
    "lip": 7,
    "sie": 8,
    "wrz": 9,
    "paź": 10,
    "paz": 10,
    "lis": 11,
    "gru": 12,
}
_EN = re.compile(r"^(\w{3})\w*\.? (\d{1,2}), (\d{4}),? (\d{1,2}):(\d{2})(?::(\d{2}))?\s*([AaPp]\.?[Mm]\.?)?$")
_DAY_FIRST = re.compile(r"^(\d{1,2})\.? (\w{3})\w*\.? (\d{4}),? (\d{1,2}):(\d{2})(?::(\d{2}))?$")


def parse_date(text: str) -> datetime:
    """UTC date from the export, as a naive datetime. Accepts English, Polish and ISO formats."""
    value = text.strip()
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(UTC).replace(tzinfo=None) if parsed.tzinfo else parsed
    except ValueError:
        pass
    if m := _EN.match(value):
        month, day, year, hour, minute, second, ampm = m.groups()
    elif m := _DAY_FIRST.match(value):
        day, month, year, hour, minute, second = m.groups()
        ampm = None
    else:
        raise ValueError(f"unknown date format: {value!r}")
    month_no = _MONTHS.get(month.lower())
    if not month_no:
        raise ValueError(f"unknown month in {value!r}")
    hour_no = int(hour)
    if ampm:
        pm = ampm.lower().startswith("p")
        hour_no = hour_no % 12 + (12 if pm else 0)
    return datetime(int(year), month_no, int(day), hour_no, int(minute), int(second or 0))


def _number(text: str | None) -> float | None:
    if text is None:
        return None
    value = text.strip().replace(" ", "").replace(" ", "")
    if not value:
        return None
    if "," in value and "." not in value:
        value = value.replace(",", ".")
    value = value.replace(",", "")
    try:
        return float(value)
    except ValueError:
        return None


# --- reading -----------------------------------------------------------------------------------


def read_csv(data: bytes, tz: ZoneInfo) -> list[dict[str, Any]]:
    """Rows of ``activities.csv`` as rows of the ``activities`` table."""
    text = data.decode("utf-8-sig", errors="replace")
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as exc:  # e.g. a field over the csv module's limit
        raise ArchiveError("row", str(exc)) from exc
    if not rows:
        raise ArchiveError("empty")
    header = [h.strip() for h in rows[0]]
    missing = [c for c in REQUIRED if c not in header]
    if missing:
        raise ArchiveError("columns", ", ".join(header[:40]))

    def columns(name: str) -> list[int]:
        return [i for i, h in enumerate(header) if h == name]

    def last(row: list[str], name: str) -> str | None:
        """The last non-empty value of a (possibly repeated) column."""
        for i in reversed(columns(name)):
            if i < len(row) and row[i].strip():
                return row[i]
        return None

    distance_cols = columns("Distance")
    out = []
    for line, row in enumerate(rows[1:], start=2):
        if not any(cell.strip() for cell in row):
            continue

        def get(name: str, row: list[str] = row) -> str:
            index = header.index(name)
            return row[index] if index < len(row) else ""

        try:
            activity_id = int(get("Activity ID"))
            started = parse_date(get("Activity Date"))
        except ValueError as exc:
            raise ArchiveError("row", f"line {line}: {exc}") from exc
        # metres: the second "Distance" column; with only one column it is in kilometres
        if len(distance_cols) > 1:
            distance = _number(row[distance_cols[-1]] if distance_cols[-1] < len(row) else "")
        else:
            km = _number(last(row, "Distance"))
            distance = km * 1000 if km is not None else None
        elapsed = _number(last(row, "Elapsed Time")) or 0
        moving = _number(last(row, "Moving Time")) or elapsed
        local = started.replace(tzinfo=UTC).astimezone(tz).replace(tzinfo=None)
        out.append(
            {
                "id": activity_id,
                "name": get("Activity Name").strip() if "Activity Name" in header else "",
                "sport_type": sport_type(get("Activity Type")),
                "start_date": started.isoformat() + "Z",
                "start_date_local": local.isoformat(),
                "distance": round(distance or 0, 1),
                "moving_time": int(moving),
                "elapsed_time": int(elapsed),
                "elevation_gain": round(_number(last(row, "Elevation Gain")) or 0, 1),
                "average_speed": _number(last(row, "Average Speed")),
                "average_heartrate": _number(last(row, "Average Heart Rate")),
                "max_heartrate": _number(last(row, "Max Heart Rate")),
                "summary_polyline": None,
                "gear_id": None,
                "source": SOURCE,
                "_file": last(row, "Filename"),  # route file in the ZIP, read later in the background
                "raw": json.dumps(
                    dict(zip(header, row, strict=False)), ensure_ascii=False, separators=(",", ":")
                ),
            }
        )
    return out


def read_file(path: Path, tz: ZoneInfo) -> list[dict[str, Any]]:
    """A Strava export ZIP or a bare ``activities.csv``."""
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = [n for n in archive.namelist() if n.lower().rsplit("/", 1)[-1] == "activities.csv"]
            if not names:
                raise ArchiveError("no_csv")
            with archive.open(min(names, key=len)) as member:
                data = member.read(MAX_CSV + 1)
    else:
        if path.stat().st_size > MAX_CSV:
            raise ArchiveError("too_large")
        data = path.read_bytes()
    if len(data) > MAX_CSV:  # unpacked; a small ZIP may hold a huge file
        raise ArchiveError("too_large")
    return read_csv(data, tz)
