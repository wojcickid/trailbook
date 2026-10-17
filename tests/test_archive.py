import io
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from trailbook.archive import ArchiveError, parse_date, read_csv, read_file, sport_type

WARSAW = ZoneInfo("Europe/Warsaw")

# Shape of a real Strava export: repeated "Elapsed Time" and "Distance" columns (the first Distance
# in the athlete's units, the second in metres), quoted dates in UTC, display names of sport types.
CSV = (
    "Activity ID,Activity Date,Activity Name,Activity Type,Activity Description,Elapsed Time,Distance,"
    "Max Heart Rate,Relative Effort,Commute,Elapsed Time,Moving Time,Distance,Max Speed,Average Speed,"
    "Elevation Gain,Average Heart Rate\n"
    '111,"Sep 28, 2024, 7:01:23 AM",Morning Run,Run,,3000,10.02,172.0,50,false,3000,2940,10020.5,4.1,3.41,85.0,151.2\n'  # noqa: E501
    '222,"Jul 6, 2025, 4:30:00 PM",Ridge,Trail Run,,9000,24.10,180.0,120,false,9000,8800,24100.0,3.9,2.74,1250.0,\n'  # noqa: E501
    '333,"Jan 2, 2026, 6:00:00 PM",Gym,Weight Training,,3600,0.00,,,false,3600,,0.0,,,0.0,110.0\n'
)


def test_parses_strava_export_rows():
    rows = read_csv(CSV.encode(), WARSAW)
    assert [r["id"] for r in rows] == [111, 222, 333]
    run, trail, gym = rows
    assert run["distance"] == 10020.5 and run["moving_time"] == 2940 and run["elapsed_time"] == 3000
    assert run["start_date"] == "2024-09-28T07:01:23Z"
    assert run["start_date_local"] == "2024-09-28T09:01:23"  # UTC+2 in summer
    assert gym["start_date_local"] == "2026-01-02T19:00:00"  # UTC+1 in winter
    assert run["average_heartrate"] == 151.2 and run["max_heartrate"] == 172.0
    assert trail["sport_type"] == "TrailRun" and trail["elevation_gain"] == 1250.0
    assert trail["average_heartrate"] is None
    assert gym["sport_type"] == "WeightTraining" and gym["distance"] == 0 and gym["moving_time"] == 3600
    assert all(r["source"] == "archive" for r in rows)


def test_reads_activities_csv_from_zip(tmp_path):
    path = tmp_path / "export_12345.zip"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("activities.csv", CSV)
        z.writestr("activities/111.gpx", "<gpx/>")
        z.writestr("profile.csv", "x")
    assert len(read_file(path, WARSAW)) == 3


def test_reads_bare_csv_and_rejects_other_files(tmp_path):
    csv_path = tmp_path / "activities.csv"
    csv_path.write_text(CSV)
    assert len(read_file(csv_path, WARSAW)) == 3

    with pytest.raises(ArchiveError) as err:
        read_csv(b"name,value\nx,1\n", WARSAW)
    assert err.value.code == "columns" and "name, value" in err.value.detail

    empty_zip = tmp_path / "other.zip"
    with zipfile.ZipFile(empty_zip, "w") as z:
        z.writestr("readme.txt", "hi")
    with pytest.raises(ArchiveError) as err:
        read_file(empty_zip, WARSAW)
    assert err.value.code == "no_csv"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Sep 28, 2024, 7:01:23 AM", datetime(2024, 9, 28, 7, 1, 23)),
        ("Sep 28, 2024, 12:05:00 PM", datetime(2024, 9, 28, 12, 5)),
        ("Sep 28, 2024, 12:05:00 AM", datetime(2024, 9, 28, 0, 5)),
        ("28 wrz 2024, 19:01:23", datetime(2024, 9, 28, 19, 1, 23)),
        ("2024-09-28 07:01:23", datetime(2024, 9, 28, 7, 1, 23)),
    ],
)
def test_parse_date_formats(text, expected):
    assert parse_date(text) == expected


def test_sport_type_names():
    assert sport_type("Run") == "Run"
    assert sport_type("Trail Run") == "TrailRun"
    assert sport_type("E-Bike Ride") == "EBikeRide"
    assert sport_type("Rock Climb") == "RockClimbing"
    assert sport_type("Something New") == "SomethingNew"


def test_import_endpoint(client):
    body = io.BytesIO()
    with zipfile.ZipFile(body, "w") as z:
        z.writestr("activities.csv", CSV)
    response = client.post("/api/import?name=export.zip&tz=Europe/Warsaw", content=body.getvalue())
    assert response.json() == {
        "imported": 3,
        "total": 3,
        "manual_removed": 0,
        "races_moved": 0,
        "skipped_after_garmin": 0,
    }
    status = client.get("/api/status").json()
    assert status["mode"] == "archive" and status["last_import"]["count"] == 3
    # importing again updates the same activities instead of duplicating them
    assert client.post("/api/import?tz=UTC", content=CSV.encode()).json()["total"] == 3
    assert client.post("/api/import?tz=Mars/Base", content=CSV.encode()).status_code == 400
    bad = client.post("/api/import", content=b"a,b\n1,2\n")
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "columns"


def test_import_replaces_demo_data(client):
    client.post("/api/setup/demo")
    assert client.post("/api/import?tz=UTC", content=CSV.encode()).json()["total"] == 3
    assert client.get("/api/status").json()["mode"] == "archive"
