import re
import time
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import pytest

from tests.conftest import CLIENT_ID, CLIENT_SECRET


def connect(client) -> None:
    assert (
        client.post(
            "/api/setup/app", json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET}
        ).status_code
        == 200
    )
    login = client.get("/auth/strava/login")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    done = client.get(f"/auth/strava/callback?state={state}&code=c0de&scope=read,activity:read_all")
    assert done.headers["location"] == "/?connected=1"


def test_fresh_instance_starts_in_setup(client):
    s = client.get("/api/status").json()
    assert s["mode"] == "setup" and s["setup"]["has_app"] is False
    assert s["setup"]["redirect_uri"] == "http://testserver/auth/strava/callback"
    assert s["setup"]["callback_domain"] == "testserver"


def test_secret_is_validated_and_never_returned(client):
    assert client.post("/api/setup/app", json={"client_id": "abc", "client_secret": "x"}).status_code == 422
    client.post("/api/setup/app", json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})
    body = client.get("/api/status").text
    assert CLIENT_SECRET not in body and CLIENT_ID in body


def test_oauth_flow_and_sync(client, fake_strava, make_app):
    connect(client)
    app = client.app
    assert ("exchange", "c0de") in fake_strava.calls
    status = client.get("/api/status").json()
    assert status["mode"] == "strava" and status["athlete"]["firstname"] == "Ada"

    app.state.syncer.run_once()
    assert client.get("/api/status").json()["activities"] == 7
    pages = [c for c in fake_strava.calls if c[0] == "list"]
    assert [c[3] for c in pages] == [1, 2, 3, 4]  # 3 + 3 + 1 + empty page

    # incremental: only newer activities are requested the second time
    fake_strava.calls.clear()
    app.state.syncer.run_once()
    after = [c[2] for c in fake_strava.calls if c[0] == "list"][0]
    assert after > 0


def test_callback_rejects_wrong_state_and_missing_scope(client):
    client.post("/api/setup/app", json={"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})
    client.get("/auth/strava/login")
    assert (
        client.get("/auth/strava/callback?state=forged&code=x&scope=read,activity:read_all").headers[
            "location"
        ]
        == "/?error=state"
    )
    login = client.get("/auth/strava/login")
    state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
    assert (
        client.get(f"/auth/strava/callback?state={state}&code=x&scope=read").headers["location"]
        == "/?error=scope"
    )
    assert client.get("/auth/strava/callback?error=access_denied").headers["location"] == "/?error=denied"


def test_expired_token_is_refreshed(client, fake_strava):
    connect(client)
    db = client.app.state.db
    token = db.get("strava_token")
    db.set("strava_token", {**token, "expires_at": time.time() - 10})
    client.app.state.syncer.run_once()
    assert ("refresh", "ref") in fake_strava.calls
    assert db.get("strava_token")["access_token"] == "acc2"


def test_rate_limit_pauses_and_resumes(client, fake_strava):
    connect(client)
    fake_strava.rate_limit_once = True
    client.app.state.syncer.run_once()
    assert client.get("/api/status").json()["activities"] == 7


def test_reset_deauthorizes_and_deletes_everything(client, fake_strava):
    connect(client)
    client.app.state.syncer.run_once()
    client.post(
        "/api/goals",
        json={
            "year": date.today().year,
            "period": "week",
            "metric": "distance",
            "target": 30000,
            "sport_group": "run",
        },
    )
    before = client.get("/api/reset").json()
    assert before["activities"] == client.get("/api/status").json()["activities"] > 0
    assert before["goals"] == len(client.get("/api/goals").json()["goals"]) == 1
    assert client.post("/api/reset").json() == {"ok": True}
    assert ("deauthorize", "acc") in fake_strava.calls
    s = client.get("/api/status").json()
    assert s["mode"] == "setup" and s["activities"] == 0 and s["setup"]["has_app"] is False
    assert set(client.get("/api/reset").json().values()) == {0}


def test_demo_mode(client):
    assert client.post("/api/setup/demo").json() == {"ok": True}
    s = client.get("/api/status").json()
    assert s["mode"] == "demo" and s["activities"] > 300
    dash = client.get("/api/dashboard").json()
    early_january = date.today().timetuple().tm_yday <= 7  # the demo may have no run this year yet
    assert dash["recent"] and len(dash["weekly"]) == 12
    assert dash["year"]["current"]["count"] > 0 or early_january
    client.post("/api/reset")
    assert client.get("/api/status").json()["mode"] == "setup"


def test_demo_from_environment(make_app):
    from fastapi.testclient import TestClient

    assert TestClient(make_app(demo=True)).get("/api/status").json()["mode"] == "demo"


def test_settings_validation(client):
    assert client.put("/api/settings", json={"language": "pl", "units": "imperial"}).status_code == 200
    assert client.put("/api/settings", json={"default_group": "ride"}).status_code == 200
    assert client.get("/api/status").json()["settings"] == {
        "language": "pl",
        "units": "imperial",
        "default_group": "ride",
        "home": None,
        "theme": "forest",
        "nav_order": None,
        "dashboard_order": None,
    }
    assert client.put("/api/settings", json={"home": {"lat": 51.19612345, "lon": 22.545}}).status_code == 200
    assert client.get("/api/status").json()["settings"]["home"] == {"lat": 51.196123, "lon": 22.545}
    client.put("/api/settings", json={"units": "metric"})  # leaving home out keeps it
    assert client.get("/api/status").json()["settings"]["home"] == {"lat": 51.196123, "lon": 22.545}
    client.put("/api/settings", json={"home": None})
    assert client.get("/api/status").json()["settings"]["home"] is None
    assert client.put("/api/settings", json={"home": {"lat": 91, "lon": 0}}).status_code == 422
    assert client.put("/api/settings", json={"language": "xx"}).status_code == 400
    assert client.put("/api/settings", json={"default_group": "chess"}).status_code == 400


def test_theme(client):
    assert 'data-theme="forest"' in client.get("/").text  # the default
    assert client.put("/api/settings", json={"theme": "berry"}).status_code == 200
    assert client.get("/api/status").json()["settings"]["theme"] == "berry"
    page = client.get("/").text
    assert 'data-theme="berry"' in page and "{{theme}}" not in page
    assert client.put("/api/settings", json={"theme": "lavender"}).status_code == 200  # a pastel one
    assert 'data-theme="lavender"' in client.get("/").text
    client.put("/api/settings", json={"theme": "berry"})
    assert client.put("/api/settings", json={"theme": "neon"}).status_code == 400
    assert client.get("/api/status").json()["settings"]["theme"] == "berry"


def test_activities_sorting_and_paging(client):
    client.post("/api/setup/demo")
    page = client.get("/api/activities?limit=5&sort=distance&order=desc").json()
    distances = [a["distance"] for a in page["items"]]
    assert len(distances) == 5 and distances == sorted(distances, reverse=True)
    assert page["total"] > 300


def test_activities_by_distance_and_start_place(client):
    from trailbook.demo import HOME

    client.post("/api/setup/demo")
    runs = client.get("/api/activities?group=run&min_distance=6300&max_distance=7700&limit=200").json()
    assert runs["total"] > 0 and all(6300 <= a["distance"] <= 7700 for a in runs["items"])

    near = f"near={HOME[0]},{HOME[1]}&radius=2000"
    home = client.get(f"/api/activities?group=run&limit=200&{near}").json()
    everything = client.get("/api/activities?group=run&limit=1").json()
    assert 0 < home["total"] <= everything["total"]
    # the counts per group stay those of the whole history, for the chips
    assert home["groups"] == everything["groups"]
    both = client.get(f"/api/activities?group=run&min_distance=6300&max_distance=7700&{near}").json()
    assert 0 < both["total"] <= min(runs["total"], home["total"])
    assert client.get("/api/activities?near=0,0").json()["total"] == 0
    assert client.get("/api/activities?near=x,y").status_code == 422
    assert client.get("/api/activities?near=95,10").status_code == 400


def test_changelog(client):
    from trailbook import __version__

    text = client.get("/api/changelog").json()["text"]
    assert f"## [{__version__}]" in text


def test_instance_name(tmp_path, fake_strava, monkeypatch):
    from fastapi.testclient import TestClient

    from trailbook.app import create_app
    from trailbook.config import Config

    monkeypatch.setenv("TRAILBOOK_NAME", "Fit<Anna>")
    monkeypatch.setenv("TRAILBOOK_DATA_DIR", str(tmp_path))
    page = TestClient(create_app(Config.from_env(), client_factory=fake_strava)).get("/").text
    assert "<title>Fit&lt;Anna&gt;</title>" in page and 'data-name="Fit&lt;Anna&gt;"' in page
    assert "{{name}}" not in page


def test_frontend_and_health(client):
    from trailbook import __version__

    assert client.get("/healthz").json() == {"status": "ok"}
    page = client.get("/")
    assert "<title>Trailbook</title>" in page.text and page.headers["cache-control"] == "no-cache"
    # each release gets new asset URLs, and assets are revalidated, so phones never keep stale files
    assert (
        f"/static/app.js?v={__version__}" in page.text and f"/static/style.css?v={__version__}" in page.text
    )
    assert client.get(f"/static/app.js?v={__version__}").headers["cache-control"] == "no-cache"
    assert client.get("/static/i18n/pl.json").status_code == 200
    borders = client.get("/static/vendor/naturalearth/countries-50m.geojson").json()
    assert borders["type"] == "FeatureCollection" and len(borders["features"]) > 200


def test_dashboard_and_activities_by_group(client):
    client.post("/api/setup/demo")
    dash = client.get("/api/dashboard").json()
    assert dash["group"] == "run"  # demo has the most runs
    assert set(dash["groups"]) == {"run", "walk", "ride", "swim", "other"}
    assert all(a["group"] == "run" for a in dash["recent"])

    history = client.get("/api/activities?limit=1").json()["groups"]  # whole history, not only last year
    other = client.get("/api/dashboard?group=other").json()
    assert other["measure"] == "time" and other["all_time"]["count"] == history["other"]
    assert client.get("/api/dashboard?group=all").json()["all_time"]["count"] == sum(history.values())

    swims = client.get("/api/activities?group=swim&limit=200").json()
    assert swims["total"] == history["swim"]
    assert {a["sport_type"] for a in swims["items"]} == {"Swim"}

    client.put("/api/settings", json={"default_group": "walk"})
    assert client.get("/api/dashboard").json()["group"] == "walk"


def test_period_endpoint(client):
    client.post("/api/setup/demo")
    p = client.get("/api/period?kind=month&group=run").json()
    assert p["kind"] == "month" and p["group"] == "run" and p["buckets"]
    assert client.get("/api/period?kind=year&anchor=2025-06-01").json()["start"] == "2025-01-01"
    assert client.get("/api/period?anchor=not-a-date").status_code == 400


def test_inactive_application_is_reported(client, fake_strava, monkeypatch):
    from trailbook.strava import AppInactive

    connect(client)

    def inactive(*args, **kwargs):
        raise AppInactive("inactive")

    monkeypatch.setattr(fake_strava, "list_activities", inactive)
    client.app.state.syncer.run_once()
    sync = client.get("/api/status").json()["sync"]
    assert sync["error_code"] == "inactive"
    # after disconnecting, the old error is gone (it would otherwise show next to an imported archive)
    client.post("/api/reset")
    assert client.get("/api/status").json()["sync"]["error_code"] is None


def test_records_endpoint(client):
    client.post("/api/setup/demo")
    distances = client.get("/api/records").json()["distances"]
    assert distances and distances[0]["key"] == "5k" and distances[0]["count"] > 0
    assert all(d["best"]["group"] == "run" for d in distances)


def test_heatmap_and_activity_endpoints(client):
    client.post("/api/setup/demo")
    data = client.get("/api/heatmap").json()
    assert data["routes"] and set(data["groups"]) <= {"run", "walk", "ride"}  # no routes for swims/workouts
    assert all(r["p"] for r in data["routes"])
    runs = client.get("/api/heatmap?group=run").json()["routes"]
    assert runs and {r["g"] for r in runs} == {"run"} and len(runs) == data["groups"]["run"]
    year = data["years"][0]
    assert len(client.get(f"/api/heatmap?year={year}").json()["routes"]) < len(data["routes"])
    one = client.get(f"/api/activity/{runs[0]['id']}").json()
    assert one["summary_polyline"] == runs[0]["p"] and one["group"] == "run"
    assert client.get("/api/activity/1").status_code == 404
    status = client.get("/api/status").json()
    assert status["map"]["tiles"].startswith("https://") and status["tracks"]["running"] is False


def test_reset_discards_a_pending_route_import(client):
    importer = client.app.state.importer
    importer.zip_path.write_bytes(b"PK")
    importer.list_path.write_text("{}")
    client.post("/api/reset")
    assert not importer.zip_path.exists() and not importer.list_path.exists()


def test_calendar_and_year_endpoints(client):
    from datetime import date

    client.post("/api/setup/demo")
    cal = client.get("/api/calendar?group=run").json()
    assert cal["days"] and date.fromisoformat(cal["start"]).weekday() == 0  # starts on a Monday
    assert client.get("/api/calendar?start=2026-02-01&end=2026-01-01").status_code == 400
    year = date.today().year
    y = client.get(f"/api/year/{year}").json()
    early_january = date.today().timetuple().tm_yday <= 7  # the demo may have no run this year yet
    # on its last day the year is compared as a whole, no longer as a running one
    assert y["running"] == (date.today() < date(year, 12, 31))
    assert y["year"] == year and (y["total"]["count"] > 0 or early_january)
    assert client.get(f"/api/year/{year + 1}").status_code == 404
    assert client.get("/api/year/all").json()["year"] is None
    assert client.get("/api/year/nonsense").status_code == 404
    assert client.get(f"/api/year/{year}?group=run").json()["group"] == "run"
    assert client.get(f"/api/year/{year}?group=nonsense").status_code == 400
    recap = client.get(f"/api/recap/{year - 1}").json()
    assert recap["year"] == year - 1 and not recap["running"] and recap["routes"] and recap["active_dates"]
    assert {"goals", "period_goals", "races", "courses"} <= recap.keys()
    assert client.get(f"/api/recap/{year + 1}").status_code == 404
    assert client.get(f"/api/recap/{year}?group=nonsense").status_code == 400
    assert client.get(f"/api/recap/{year - 1}?group=ride,run").json()["group"] == "run,ride"
    assert client.get(f"/api/recap/{year - 1}?group=run,nonsense").status_code == 400


def test_races_and_form_endpoints(client):
    client.post("/api/setup/demo")
    longest = client.get("/api/activities?group=run&sort=distance&limit=1").json()["items"][0]
    race = client.post("/api/races", json={"activity_id": longest["id"]}).json()["id"]
    assert (
        client.post(
            "/api/races", json={"name": "Planned", "date": "2030-05-01", "distance": 10000}
        ).status_code
        == 200
    )
    assert client.post("/api/races", json={"name": "", "date": "2030-05-01"}).status_code == 422
    assert client.post("/api/races", json={"activity_id": 1}).status_code == 404
    races = client.get("/api/races").json()["races"]
    assert races[0]["name"] == "Planned" and races[1]["activity"]["id"] == longest["id"]
    prep = client.get(f"/api/races/{race}/prep?weeks=8").json()
    assert len(prep["weeks"]) == 8 and prep["summary"]["runs"] > 0
    assert client.get("/api/races/999/prep").status_code == 404
    assert client.delete(f"/api/races/{race}").json() == {"ok": True}
    form = client.get("/api/form").json()
    assert form["runs"] > 0 and form["monthly"] and form["reference_hr"] == 150


def test_goals_endpoints(client):
    client.post("/api/setup/demo")
    years = client.get("/api/goals").json()["year_totals"]["run"]
    last_year = int(next(y for y in years if int(y) < date.today().year))
    this_year = date.today().year
    post = lambda **f: client.post("/api/goals", json={"sport_group": "run", "year": this_year} | f)  # noqa: E731
    assert post(target=1_000_000).status_code == 200
    assert post(beat_year=last_year).status_code == 200
    assert post().json()["detail"]["code"] == "target"  # neither a target nor a year to beat
    assert post(target=1000, beat_year=last_year).json()["detail"]["code"] == "target"
    assert post(beat_year=1990).json()["detail"]["code"] == "beat_year"
    assert post(target=1000, year=1999).json()["detail"]["code"] == "year"
    assert post(target=1000, metric="speed").json()["detail"]["code"] == "invalid"
    goals = client.get("/api/goals").json()["goals"]
    assert len(goals) == 2 and goals[1]["target"] == pytest.approx(years[str(last_year)]["distance"])
    assert goals[0]["dashboard"] == 1  # new goals are shown on the dashboard
    assert client.patch(f"/api/goals/{goals[0]['id']}", json={"dashboard": False}).status_code == 200
    assert client.get("/api/goals").json()["goals"][0]["dashboard"] == 0
    assert client.patch("/api/goals/999", json={"dashboard": True}).status_code == 404
    assert client.delete(f"/api/goals/{goals[0]['id']}").status_code == 200
    assert len(client.get("/api/goals").json()["goals"]) == 1
    # every week / month: a fixed target only, listed before the yearly ones
    assert post(period="week", target=20000, sport_group="walk", year=1990).status_code == 200
    assert post(period="month", metric="time", target=36000).status_code == 200
    assert post(period="week", beat_year=last_year).json()["detail"]["code"] == "target"
    assert post(period="day", target=1000).json()["detail"]["code"] == "invalid"
    week, month, year = client.get("/api/goals").json()["goals"]
    assert (week["period"], month["period"], year["period"]) == ("week", "month", "year")
    assert week["year"] == this_year and len(week["history"]) == 8 and "streak" in month
    assert week["rule"]["mode"] == "fixed" and week["target"] == 20000
    # auto: limits are needed and must make sense
    auto = {"period": "week", "mode": "auto"}
    assert post(**auto).json()["detail"]["code"] == "auto"
    assert post(**auto, min_target=10000, max_target=5000).json()["detail"]["code"] == "auto"
    assert post(**auto, min_target=5000, increase=150).status_code == 422
    assert post(**auto, min_target=5000).status_code == 200
    assert client.get("/api/goals").json()["goals"][1]["rule"]["increase"] == 10
    # changes: this week only, from the next week, taken back; not for yearly goals
    change = lambda gid, **f: client.post(f"/api/goals/{gid}/changes", json=f)  # noqa: E731
    assert change(week["id"], when="only", target=15000).status_code == 200
    w = client.get("/api/goals").json()["goals"][0]
    assert w["target"] == 15000 and w["usual"] == 20000
    nxt = change(week["id"], when="next", mode="auto", min_target=10000).json()["id"]
    assert client.get("/api/goals").json()["goals"][0]["upcoming"]["id"] == nxt
    assert change(week["id"], when="only", mode="auto", min_target=1).json()["detail"]["code"] == "when"
    assert change(week["id"], when="later", target=1).json()["detail"]["code"] == "when"
    assert change(year["id"], target=1).status_code == 404
    assert client.delete(f"/api/goals/{week['id']}/changes/{nxt}").status_code == 200
    assert client.delete(f"/api/goals/{week['id']}/changes/{nxt}").status_code == 404
    assert client.get("/api/goals").json()["goals"][0]["upcoming"] is None
    client.post("/api/reset")
    assert client.get("/api/goals").json()["goals"] == []


def test_api_docs_are_served_without_a_cdn(client):
    page = client.get("/api/docs")
    assert page.status_code == 200
    urls = [u for u in re.findall(r'(?:src|href|url)\s*[=:]\s*["\']([^"\']+)', page.text) if "//" in u]
    assert urls == []  # Swagger UI comes from /static/vendor
    assert client.get("/static/vendor/swagger-ui/swagger-ui-bundle.js").status_code == 200
    assert client.get("/api", follow_redirects=False).headers["location"] == "/api/docs"
    tags = {
        t
        for p in client.get("/openapi.json").json()["paths"].values()
        for op in p.values()
        for t in op["tags"]
    }
    assert {"plan", "goals", "races", "statistics", "activities", "setup", "status", "garmin"} == tags


def test_weight_goal_endpoints(client):
    client.post("/api/setup/demo")
    assert client.get("/api/weight").json()["goal"] is None
    later = (date.today() + timedelta(days=150)).isoformat()
    goal = client.put("/api/weight/goal", json={"target": 72.5, "by": later}).json()
    assert goal["target"] == 72.5 and goal["since"] == date.today().isoformat() and goal["left"] > 0
    assert client.get("/api/weight").json()["goal"]["by"] == later
    assert client.put("/api/weight/goal", json={"target": 72.5, "by": "2020-01-01"}).status_code == 422
    assert client.put("/api/weight/goal", json={"target": 5}).status_code == 422
    assert client.put("/api/weight/goal", json={"target": 74}).json()["by"] is None
    assert client.delete("/api/weight/goal").json() == {"ok": True}
    assert client.get("/api/weight").json()["goal"] is None
    client.put("/api/weight/goal", json={"target": 74})
    client.post("/api/reset")
    assert client.get("/api/weight").json() == {
        "goal": None,
        "latest": None,
        "days": [],
        "count": 0,
        "first": None,
        "change_7": None,
        "change_30": None,
    }


def test_menu_and_dashboard_order(client):
    order = ["map", "courses", "dashboard", "activities", "plan", "records", "settings"]
    assert client.put("/api/settings", json={"nav_order": order}).status_code == 200
    assert client.put("/api/settings", json={"dashboard_order": ["calendar", "summary"]}).status_code == 200
    settings = client.get("/api/status").json()["settings"]
    assert settings["nav_order"] == order and settings["dashboard_order"] == ["calendar", "summary"]
    client.put("/api/settings", json={"units": "metric"})  # leaving them out keeps them
    assert client.get("/api/status").json()["settings"]["nav_order"] == order
    assert client.put("/api/settings", json={"nav_order": ["map", "map"]}).status_code == 400
    assert client.put("/api/settings", json={"dashboard_order": ["chess"]}).status_code == 400
    assert client.put("/api/settings", json={"nav_order": None}).status_code == 200
    assert client.get("/api/status").json()["settings"]["nav_order"] is None


def test_activities_jump_to_an_older_month(client):
    client.post("/api/setup/demo")
    first = client.get("/api/activities?limit=1").json()
    assert first["matching"] == first["total"] and first["months"] == sorted(first["months"], reverse=True)
    month = first["months"][5]
    page = client.get(f"/api/activities?limit=1&until={month}-28").json()
    assert page["items"][0]["start_date_local"][:10] <= f"{month}-28"
    assert page["total"] < page["matching"] == first["total"] and page["months"] == first["months"]
    assert "months" not in client.get("/api/activities?limit=1&offset=1").json()
    assert client.get("/api/activities?until=x").status_code == 422
