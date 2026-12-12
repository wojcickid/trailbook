import gzip
import io
import struct
import zipfile

import pytest

from tests.test_archive import CSV
from trailbook import tracks


def fit_file(points: list[tuple[float, float]]) -> bytes:
    """A minimal valid FIT file: one "record" definition and a data message per point."""
    crc_table = [
        0x0000,
        0xCC01,
        0xD801,
        0x1400,
        0xF001,
        0x3C00,
        0x2800,
        0xE401,
        0xA001,
        0x6C00,
        0x7800,
        0xB401,
        0x5000,
        0x9C01,
        0x8801,
        0x4400,
    ]

    def crc(data: bytes) -> int:
        value = 0
        for byte in data:
            for nibble in (byte & 0xF, byte >> 4):
                tmp = crc_table[value & 0xF]
                value = (value >> 4) & 0x0FFF
                value = value ^ tmp ^ crc_table[nibble]
        return value

    # definition: local type 0 → global message 20 (record): position_lat, position_long (sint32), timestamp
    body = struct.pack("<BBBHB", 0x40, 0, 0, 20, 3) + bytes([0, 4, 0x85, 1, 4, 0x85, 253, 4, 0x86])
    for i, (lat, lon) in enumerate(points):
        body += struct.pack(
            "<Biii", 0x00, round(lat / tracks.SEMICIRCLES), round(lon / tracks.SEMICIRCLES), 1_000_000_000 + i
        )[:13]
    header = struct.pack("<BBHI4s", 14, 0x20, 2132, len(body), b".FIT")
    header += struct.pack("<H", crc(header))
    data = header + body
    return data + struct.pack("<H", crc(data))


ROUTE = [(50.06 + i * 0.001, 19.94 + (i % 2) * 0.001) for i in range(20)]  # zig-zag, kept by simplify


def gpx_file(points) -> bytes:
    pts = "".join(f'<trkpt lat="{a}" lon="{b}"><ele>200</ele></trkpt>' for a, b in points)
    return f'<?xml version="1.0"?><gpx xmlns="http://www.topografix.com/GPX/1/1"><trk><trkseg>{pts}</trkseg></trk></gpx>'.encode()


def tcx_file(points) -> bytes:
    pts = "".join(
        f"<Trackpoint><Position><LatitudeDegrees>{a}</LatitudeDegrees><LongitudeDegrees>{b}"
        "</LongitudeDegrees></Position></Trackpoint>"
        for a, b in points
    )
    return (
        '\n  <?xml version="1.0"?><TrainingCenterDatabase xmlns="http://www.garmin.com/xmlschemas/'
        f'TrainingCenterDatabase/v2"><Activities><Activity><Lap><Track>{pts}</Track></Lap></Activity>'
        "</Activities></TrainingCenterDatabase>"
    ).encode()


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("a.gpx", gpx_file(ROUTE)),
        ("a.tcx.gz", gzip.compress(tcx_file(ROUTE))),
        ("a.fit", fit_file(ROUTE)),
        ("a.fit.gz", gzip.compress(fit_file(ROUTE))),
    ],
    ids=["gpx", "tcx.gz", "fit", "fit.gz"],  # not the bytes: gzip has a time stamp (pytest-xdist)
)
def test_reads_all_route_formats(name, data):
    points = tracks.read_points(name, data)
    assert len(points) == len(ROUTE)
    assert points[0] == pytest.approx(ROUTE[0], abs=1e-6) and points[-1] == pytest.approx(ROUTE[-1], abs=1e-6)


def test_broken_and_unknown_files():
    with pytest.raises(tracks.TrackError):
        tracks.read_points("a.gpx", b"<gpx><trkpt")
    with pytest.raises(tracks.TrackError):
        tracks.read_points("a.kml", b"<kml/>")
    assert tracks.polyline_from_file("a.gpx", gpx_file([])) is None  # an indoor activity: no GPS
    assert tracks.read_points("a.gpx", gpx_file([(0, 0), (50.1, 19.9)])) == [(50.1, 19.9)]


def test_simplify_and_polyline_round_trip():
    straight = [(50.0 + i * 0.0001, 19.0) for i in range(1000)]
    assert tracks.simplify(straight) == [straight[0], straight[-1]]
    kept = tracks.simplify(ROUTE)
    assert len(kept) == len(ROUTE)  # every corner of the zig-zag is ~70 m off the line
    flat = lambda pts: [c for p in pts for c in p]  # noqa: E731
    assert flat(tracks.decode(tracks.encode(kept))) == pytest.approx(flat(kept), abs=1e-5)
    assert (
        tracks.encode([(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    )


def test_import_reads_routes_in_the_background(client):
    csv = CSV.replace("3000,2940,10020.5", "3000,2940,10020.5").splitlines()
    csv[0] += ",Filename"
    csv[1] += ",activities/111.fit.gz"
    csv[2] += ",activities/222.gpx"
    csv[3] += ","  # strength training: no file
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr("activities.csv", "\n".join(csv) + "\n")
        z.writestr("activities/111.fit.gz", gzip.compress(fit_file(ROUTE)))
        z.writestr("activities/222.gpx", gpx_file(ROUTE[:10]))
    assert client.post("/api/import?tz=UTC", content=body.getvalue()).json()["imported"] == 3
    importer = client.app.state.importer
    importer._thread.join(timeout=10)
    assert client.get("/api/status").json()["tracks"] == {"running": False, "done": 2, "total": 2, "found": 2}
    assert client.app.state.db.ids_with_polyline() == {111, 222}
    assert not importer.zip_path.exists()  # the archive is removed once all routes are read

    # importing the CSV again keeps the routes (the CSV has no geometry)
    client.post("/api/import?tz=UTC", content="\n".join(csv).encode())
    assert client.app.state.db.ids_with_polyline() == {111, 222}


def test_fast_fit_reader_matches_the_full_decoder():
    data = fit_file(ROUTE)
    fast, full = tracks._fit_fast(data), tracks._fit_full(data)  # same points, faster
    assert len(fast) == len(full) and all(a == pytest.approx(b) for a, b in zip(fast, full, strict=True))
    with pytest.raises(ValueError):
        tracks._fit_fast(b"not a fit file at all")
    with pytest.raises(tracks.TrackError):  # unreadable even for the full decoder: skipped, not a crash
        tracks.read_points("broken.fit", b"\x0e\x20" + b"\x00" * 12)


def test_start_point_without_decoding_everything():
    points = [(51.19612, 22.54501), (51.2, 22.55), (51.21, 22.56)]
    assert tracks.start(tracks.encode(points)) == points[0]
    assert tracks.start("") is None and tracks.start(None) is None and tracks.start("_") is None
    assert 100 < tracks.metres_between((51.0, 22.0), (51.001, 22.0)) < 112
