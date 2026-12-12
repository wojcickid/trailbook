"""Paths the review of 0.27.0 found untested: number formats of the archive, upload limits and clean-up,
leaving demo for Strava, Garmin's error mapping and paging."""

from pathlib import Path

import pytest

from tests.test_app import connect
from tests.test_garmin import app, fake_garmin, gclient, summary  # noqa: F401 (fixtures)
from tests.test_garmin import connect as garmin_connect
from trailbook import app as app_module
from trailbook import archive, garmin


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("10.5", 10.5),
        ("10,5", 10.5),  # a decimal comma
        ("1,234.5", 1234.5),  # a thousands comma next to a decimal point
        ("1 234.5", 1234.5),  # a thin space
        ("1 234,5", 1234.5),  # a no-break space and a decimal comma
        ("  7 ", 7.0),
        ("", None),
        ("-", None),
        (None, None),
    ],
)
def test_numbers_of_the_archive(text, number):
    assert archive._number(text) == number


def leftovers(data_dir: Path) -> list[str]:
    return [p.name for p in data_dir.glob("upload-*.tmp")]


def test_upload_over_the_limit_and_failed_imports_leave_no_files(client, monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "MAX_UPLOAD", 100)
    response = client.post("/api/import", content=b"x" * 500)
    assert response.status_code == 413 and response.json()["detail"]["code"] == "too_large"
    assert client.post("/api/import", content=b"").json()["detail"]["code"] == "empty"
    assert client.post("/api/import", content=b"not,a,strava\n1,2,3\n").status_code == 422
    assert leftovers(tmp_path) == []


def test_connecting_strava_leaves_demo(client, fake_strava):
    client.post("/api/setup/demo")
    assert client.get("/api/status").json()["activities"] > 300
    connect(client)
    status = client.get("/api/status").json()
    assert status["mode"] == "strava" and status["activities"] == 0  # the demo activities are gone
    client.app.state.syncer.run_once()
    assert client.get("/api/status").json()["activities"] == len(fake_strava.activities)


def test_garmin_errors_are_mapped(tmp_path):
    import garminconnect as gc

    client = garmin.GarminClient(tmp_path)

    def raises(exc):
        def fn():
            raise exc

        return fn

    cases = [
        (gc.GarminConnectTooManyRequestsError("429"), "rate_limited"),
        (gc.GarminConnectAuthenticationError("401"), "login"),
        (ConnectionError("network down"), None),
        (garmin.GarminError("own", "expired"), "expired"),
    ]
    for exc, code in cases:
        with pytest.raises(garmin.GarminError) as err:
            client._call(raises(exc))
        assert err.value.code == code
    assert client._call(lambda: 42) == 42


def test_garmin_pages_through_many_activities(gclient, app, fake_garmin, monkeypatch):  # noqa: F811
    monkeypatch.setattr(garmin, "PAGE", 10)
    garmin_connect(gclient)
    fake_garmin.items = [summary(i, f"2026-10-{1 + i // 2:02d}T{8 + i % 2 * 9:02d}:00:00") for i in range(25)]
    app.state.garmin.run_once()
    lists = [c for c in fake_garmin.calls if c[0] == "list"]
    assert [c[1] for c in lists] == [0, 10, 20] and app.state.garmin.state.added == 25
    # the next run reads again only the week before the newest (13 activities here): two pages, not three
    fake_garmin.calls.clear()
    app.state.garmin.run_once()
    assert [c[1] for c in fake_garmin.calls if c[0] == "list"] == [0, 10]
    assert app.state.garmin.state.added == 0


def test_route_import_resumes_after_a_restart_and_drops_a_broken_archive(tmp_path):
    import io
    import json
    import zipfile

    from tests.test_tracks import ROUTE, gpx_file
    from trailbook.db import Database
    from trailbook.trackimport import TrackImporter

    db = Database(tmp_path / "t.db")
    db.upsert_activities(
        [{**garmin.to_activity(summary(1, "2026-10-01T08:00:00")), "id": 5, "source": "archive"}]
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("activities/5.gpx", gpx_file(ROUTE))
    # what a restart in the middle of a job leaves behind
    (tmp_path / "tracks-pending.zip").write_bytes(buffer.getvalue())
    (tmp_path / "tracks-pending.json").write_text(json.dumps({"5": "activities/5.gpx"}))
    importer = TrackImporter(db, tmp_path)
    importer.resume()
    importer._thread.join(10)
    assert db.ids_with_polyline() == {5} and not (tmp_path / "tracks-pending.zip").exists()

    (tmp_path / "tracks-pending.zip").write_bytes(b"PK\x03\x04 not a zip at all")
    (tmp_path / "tracks-pending.json").write_text(json.dumps({"5": "activities/5.gpx"}))
    importer.resume()
    importer._thread.join(10)
    assert not importer.state.running and not (tmp_path / "tracks-pending.zip").exists()
