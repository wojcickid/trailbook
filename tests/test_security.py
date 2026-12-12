from fastapi.testclient import TestClient

from trailbook.app import create_app
from trailbook.config import Config


def test_writes_from_another_site_are_refused(client):
    client.post("/api/setup/demo")
    count = client.get("/api/status").json()
    # a hidden form on another site posting to /api/reset
    for headers in (
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},  # another service on a sibling subdomain
        {"Origin": "https://evil.example"},  # an older browser without Sec-Fetch-Site
        {"Origin": "null"},  # a sandboxed frame
    ):
        response = client.post("/api/reset", headers=headers)
        assert response.status_code == 403, headers
        assert response.json()["detail"]["code"] == "cross_site"
    assert client.get("/api/status").json() == count  # nothing deleted
    # reading stays possible, the page itself is not affected
    assert client.get("/api/status", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 200


def test_writes_from_the_page_itself_and_from_scripts_pass(client):
    client.post("/api/setup/demo")
    assert client.post("/api/reset", headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
    client.post("/api/setup/demo")
    assert client.post("/api/reset", headers={"Origin": "http://testserver"}).status_code == 200
    client.post("/api/setup/demo")
    assert client.post("/api/reset").status_code == 200  # Home Assistant, curl: no browser headers


def test_origin_of_the_public_address_behind_a_proxy(tmp_path, fake_strava):
    config = Config(data_dir=tmp_path, public_url="https://runs.example.com", sync_interval=3600, demo=True)
    client = TestClient(create_app(config, client_factory=fake_strava))
    # the proxy passes another Host than the browser saw
    ok = client.put("/api/settings", json={}, headers={"Origin": "https://runs.example.com"})
    assert ok.status_code != 403


def test_allowed_hosts(tmp_path, fake_strava):
    config = Config(
        data_dir=tmp_path,
        public_url=None,
        sync_interval=3600,
        demo=True,
        allowed_hosts=("runs.example.com",),
    )
    client = TestClient(create_app(config, client_factory=fake_strava))
    assert client.get("/healthz", headers={"Host": "runs.example.com"}).status_code == 200
    assert client.get("/healthz", headers={"Host": "127.0.0.1:8080"}).status_code == 200  # health check
    assert client.get("/api/status", headers={"Host": "attacker.example"}).status_code == 400  # rebinding


def test_allowed_hosts_from_the_environment(monkeypatch):
    monkeypatch.setenv("TRAILBOOK_ALLOWED_HOSTS", " Runs.example.com, 192.168.1.5 ,")
    assert Config.from_env().allowed_hosts == ("runs.example.com", "192.168.1.5")


def test_zip_bomb_csv_is_refused(client, monkeypatch, tmp_path):
    import io
    import zipfile

    from trailbook import archive

    monkeypatch.setattr(archive, "MAX_CSV", 1000)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("activities.csv", "Activity ID," + "x" * 5000)
    response = client.post("/api/import", content=buffer.getvalue())
    assert response.status_code == 422 and response.json()["detail"]["code"] == "too_large"
    big_csv = client.post("/api/import", content=b"Activity ID," + b"x" * 5000)
    assert big_csv.json()["detail"]["code"] == "too_large"


def test_huge_csv_field_is_a_clear_error(client):
    response = client.post("/api/import", content=b'Activity ID\n"' + b"x" * 200_000 + b'"\n')
    assert response.status_code == 422 and response.json()["detail"]["code"] == "row"


def test_gzip_and_zip_bombs_in_route_files_are_refused(monkeypatch):
    import gzip
    import io
    import zipfile

    import pytest

    from trailbook import tracks

    monkeypatch.setattr(tracks, "MAX_FILE", 1000)
    bomb = gzip.compress(b"<gpx>" + b" " * 100_000)
    with pytest.raises(tracks.TrackError):
        tracks.read_points("a.gpx.gz", bomb)
    with pytest.raises(tracks.TrackError):
        tracks.gunzip(b"not gzip")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("a.gpx", b" " * 100_000)
    with zipfile.ZipFile(buffer) as z, pytest.raises(tracks.TrackError):
        tracks.read_member(z, "a.gpx")


def test_health_check_fails_when_the_database_is_broken(client, tmp_path):
    assert client.get("/healthz").status_code == 200
    db_file = tmp_path / "trailbook.db"
    for suffix in ("-wal", "-shm"):
        (tmp_path / f"trailbook.db{suffix}").unlink(missing_ok=True)
    db_file.write_bytes(b"this is not a database" * 100)
    response = client.get("/healthz")
    assert response.status_code == 503 and response.json()["error"] == "database"


def test_security_headers(client):
    page = client.get("/")
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert page.headers["x-content-type-options"] == "nosniff"
    assert page.headers["x-frame-options"] == "SAMEORIGIN"
    assert client.get("/api/status").headers["x-content-type-options"] == "nosniff"
    assert client.get("/api/docs").status_code == 200  # Swagger UI has its own inline script: no CSP there
    assert "content-security-policy" not in client.get("/api/docs").headers
