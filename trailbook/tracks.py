"""Route geometry from activity files (GPX, TCX, FIT, optionally gzipped) for the heatmap.

The Strava archive has one file per activity in ``activities/``. Only latitude and longitude are read;
each route is simplified (Douglas–Peucker, a few metres) and stored as an encoded polyline, the same
compact format the Strava API uses for ``map.summary_polyline``.
"""

import io
import math
import struct
import xml.etree.ElementTree as ET
import zlib
from collections.abc import Iterable

import fitdecode

Point = tuple[float, float]  # (latitude, longitude) in degrees

SEMICIRCLES = 180 / 2**31  # FIT stores coordinates as signed 32-bit "semicircles"
TOLERANCE_M = 5.0  # simplification tolerance; small enough that streets keep their shape
# One activity file, unpacked. A 100 km run recorded every second is ~30 MB of GPX; a file that unpacks
# to more is a "ZIP bomb" that would fill the memory.
MAX_FILE = 64 * 1024**2


class TrackError(Exception):
    """The file is not a route Trailbook can read (unknown format, broken file)."""


def gunzip(data: bytes, limit: int | None = None) -> bytes:
    """Unpacks gzip data, refusing more than ``limit`` (default MAX_FILE) bytes of output."""
    limit = limit or MAX_FILE
    unpacker = zlib.decompressobj(wbits=31)
    try:
        out = unpacker.decompress(data, limit + 1)
    except zlib.error as exc:
        raise TrackError(f"broken gzip: {exc}") from exc
    if len(out) > limit:
        raise TrackError("file too large when unpacked")
    return out


def read_member(archive, name: str, limit: int | None = None) -> bytes:
    """One file of a ZIP, refusing more than ``limit`` (default MAX_FILE) bytes, whatever its header says."""
    limit = limit or MAX_FILE
    with archive.open(name) as member:
        data = member.read(limit + 1)
    if len(data) > limit:
        raise TrackError(f"{name}: file too large when unpacked")
    return data


# --- reading -----------------------------------------------------------------------------------


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _gpx(data: bytes) -> list[Point]:
    points = []
    for _, el in ET.iterparse(io.BytesIO(data)):
        if _local(el.tag) == "trkpt":
            points.append((float(el.get("lat")), float(el.get("lon"))))
        el.clear()
    return points


def _tcx(data: bytes) -> list[Point]:
    points = []
    for _, el in ET.iterparse(io.BytesIO(data.lstrip())):  # some TCX files start with whitespace
        if _local(el.tag) == "Position":
            values = {_local(c.tag): c.text for c in el}
            if values.get("LatitudeDegrees") and values.get("LongitudeDegrees"):
                points.append((float(values["LatitudeDegrees"]), float(values["LongitudeDegrees"])))
            el.clear()
    return points


RECORD = 20  # FIT global message number of "record" (one sample: time, position, heart rate, ...)
INVALID_SINT32 = 0x7FFFFFFF


def _fit_fast(data: bytes) -> list[Point]:
    """Reads only position_lat/position_long of "record" messages and skips everything else.

    About 50 times faster than decoding every field; a FIT file of a long run has tens of thousands of
    records with a dozen fields each. Raises ValueError on anything unexpected (the caller then falls back
    to the complete decoder)."""
    points: list[Point] = []
    pos = 0
    while pos + 12 <= len(data):  # a file may contain several chained FIT files
        header_size = data[pos]
        data_size = struct.unpack_from("<I", data, pos + 4)[0]
        if header_size not in (12, 14) or data[pos + 8 : pos + 12] != b".FIT":
            raise ValueError("not a FIT file")
        pos += header_size
        end = pos + data_size
        if end > len(data):
            raise ValueError("truncated FIT file")
        # local message type → (struct for the whole message, index of lat, index of lon, is a record)
        defs: dict[int, tuple[struct.Struct, int | None, int | None, bool]] = {}
        while pos < end:
            h = data[pos]
            pos += 1
            if h & 0x80:  # compressed timestamp header: always a data message
                local = (h >> 5) & 0x3
            elif h & 0x40:  # definition message
                local, dev = h & 0x0F, h & 0x20
                big = data[pos + 1] == 1
                global_no = struct.unpack_from(">H" if big else "<H", data, pos + 2)[0]
                count = data[pos + 4]
                pos += 5
                fmt, lat_i, lon_i, index = [">" if big else "<"], None, None, 0
                for _ in range(count):
                    num, size = data[pos], data[pos + 1]
                    pos += 3
                    if global_no == RECORD and size == 4 and num in (0, 1):
                        fmt.append("i")
                        if num == 0:
                            lat_i = index
                        else:
                            lon_i = index
                        index += 1
                    else:
                        fmt.append(f"{size}x")
                if dev:  # developer fields: only their sizes matter
                    dev_count = data[pos]
                    pos += 1
                    fmt.append(f"{sum(data[pos + 3 * i + 1] for i in range(dev_count))}x")
                    pos += 3 * dev_count
                defs[local] = (struct.Struct("".join(fmt)), lat_i, lon_i, global_no == RECORD)
                continue
            else:
                local = h & 0x0F
            definition = defs.get(local)
            if definition is None:
                raise ValueError("data message without a definition")
            layout, lat_i, lon_i, is_record = definition
            if is_record and lat_i is not None and lon_i is not None:
                values = layout.unpack_from(data, pos)
                lat, lon = values[lat_i], values[lon_i]
                if lat != INVALID_SINT32 and lon != INVALID_SINT32:
                    points.append((lat * SEMICIRCLES, lon * SEMICIRCLES))
            pos += layout.size
        pos = end + 2  # file CRC
    return points


def _fit(data: bytes) -> list[Point]:
    """Fast path first; the complete decoder (fitdecode) handles anything unusual."""
    try:
        return _fit_fast(data)
    except (ValueError, struct.error, IndexError):
        return _fit_full(data)


def _fit_full(data: bytes) -> list[Point]:
    points = []
    with fitdecode.FitReader(io.BytesIO(data), check_crc=fitdecode.CrcCheck.DISABLED) as reader:
        for frame in reader:
            if frame.frame_type != fitdecode.FIT_FRAME_DATA or frame.name != "record":
                continue
            if frame.has_field("position_lat") and frame.has_field("position_long"):
                lat, lon = frame.get_value("position_lat"), frame.get_value("position_long")
                if lat is not None and lon is not None:
                    points.append((lat * SEMICIRCLES, lon * SEMICIRCLES))
    return points


def read_points(filename: str, data: bytes) -> list[Point]:
    """All valid points of an activity file; the format is taken from the file name."""
    name = filename.lower()
    if name.endswith(".gz"):
        data, name = gunzip(data), name[:-3]
    try:
        if name.endswith(".gpx"):
            points = _gpx(data)
        elif name.endswith(".tcx"):
            points = _tcx(data)
        elif name.endswith(".fit"):
            points = _fit(data)
        else:
            raise TrackError(f"unsupported file type: {filename}")
    except (ET.ParseError, fitdecode.FitError, ValueError, EOFError, OSError) as exc:
        raise TrackError(f"{filename}: {exc}") from exc
    # (0, 0) is what some devices write before they have a GPS fix
    return [
        (lat, lon) for lat, lon in points if -90 <= lat <= 90 and -180 <= lon <= 180 and (lat, lon) != (0, 0)
    ]


# --- simplification ----------------------------------------------------------------------------


def simplify(points: list[Point], tolerance_m: float = TOLERANCE_M) -> list[Point]:
    """Douglas–Peucker on a local flat projection (fine for routes of a few hundred kilometres)."""
    if len(points) < 3:
        return list(points)
    lat0 = math.radians(sum(p[0] for p in points) / len(points))
    kx, ky = 111_320 * math.cos(lat0), 110_540  # metres per degree of longitude / latitude
    xy = [(lon * kx, lat * ky) for lat, lon in points]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:  # iterative: long ultras have tens of thousands of points
        first, last = stack.pop()
        (x1, y1), (x2, y2) = xy[first], xy[last]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        best, index = 0.0, 0
        for i in range(first + 1, last):
            px, py = xy[i]
            # distance from the chord first–last (or from the point itself when they coincide)
            dist = abs(dy * (px - x1) - dx * (py - y1)) / length if length else math.hypot(px - x1, py - y1)
            if dist > best:
                best, index = dist, i
        if best > tolerance_m:
            keep[index] = True
            stack += [(first, index), (index, last)]
    return [p for p, k in zip(points, keep, strict=True) if k]


# --- encoded polyline (Google's algorithm, precision 5) -----------------------------------------


def encode(points: Iterable[Point]) -> str:
    out, prev_lat, prev_lon = [], 0, 0
    for lat, lon in points:
        ilat, ilon = round(lat * 1e5), round(lon * 1e5)
        for value in (ilat - prev_lat, ilon - prev_lon):
            value = ~(value << 1) if value < 0 else value << 1
            while value >= 0x20:
                out.append(chr((0x20 | (value & 0x1F)) + 63))
                value >>= 5
            out.append(chr(value + 63))
        prev_lat, prev_lon = ilat, ilon
    return "".join(out)


def decode(text: str) -> list[Point]:
    points, index, lat, lon = [], 0, 0, 0
    while index < len(text):
        deltas = []
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(text[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            deltas.append(~(result >> 1) if result & 1 else result >> 1)
        lat += deltas[0]
        lon += deltas[1]
        points.append((lat / 1e5, lon / 1e5))
    return points


def start(text: str | None) -> Point | None:
    """The first point of an encoded polyline, without decoding the rest."""
    if not text:
        return None
    try:
        values, index = [], 0
        for _ in range(2):
            shift = result = 0
            while True:
                byte = ord(text[index]) - 63
                index += 1
                result |= (byte & 0x1F) << shift
                shift += 5
                if byte < 0x20:
                    break
            values.append(~(result >> 1) if result & 1 else result >> 1)
    except IndexError:  # cut off
        return None
    return values[0] / 1e5, values[1] / 1e5


def metres_between(a: Point, b: Point) -> float:
    """Distance on the ground, good enough for a few kilometres (equirectangular)."""
    lat = math.radians((a[0] + b[0]) / 2)
    return 6_371_000 * math.hypot(math.radians(b[0] - a[0]), math.radians(b[1] - a[1]) * math.cos(lat))


def polyline_from_file(filename: str, data: bytes) -> str | None:
    """Encoded, simplified route of an activity file, or None when it has no GPS points."""
    points = read_points(filename, data)
    return encode(simplify(points)) if len(points) >= 2 else None
