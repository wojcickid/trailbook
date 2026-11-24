import json

from tests.test_archive import CSV
from tests.test_garmin import app, connect, fake_garmin, gclient, summary  # noqa: F401 (fixtures)
from trailbook import details, garmin


def test_archive_row():
    raw = {
        "Activity Description": "  Ridge with friends \n",
        "Activity Gear": "Speedgoat 5",
        "Calories": "812.0",
        "Relative Effort": "120.0",
        "Max Speed": "3.9",
        "Average Grade Adjusted Pace": "2.95",
        "Average Cadence": "84.0",  # one leg
        "Total Steps": "",
        "Elevation Low": "412.0",
        "Elevation High": "1210.4",
        "Elevation Loss": "1240.0",
        "Average Watts": "",
        "Average Temperature": "0.0",  # zero means no sensor
        "Dirt Distance": "18000.0",
        "Weather Temperature": "21.0",
        "Apparent Temperature": "21.5",
        "Humidity": "0.56",
        "Wind Speed": "2.0",
        "Wind Gust": "3.1",
    }
    x = details.extras("archive", "TrailRun", json.dumps(raw))
    assert x == {
        "description": "Ridge with friends",
        "gear": "Speedgoat 5",
        "calories": 812,
        "relative_effort": 120,
        "max_speed": 3.9,
        "gap_speed": 2.95,
        "cadence": 168,  # steps per minute
        "elevation_low": 412,
        "elevation_high": 1210.4,
        "elevation_loss": 1240,
        "dirt_distance": 18000,
        "weather": {"temperature": 21, "feels_like": 21.5, "humidity": 56, "wind": 2, "gust": 3.1},
    }
    # a ride: cadence in rpm as it is, no grade adjusted pace
    ride = details.extras("archive", "Ride", json.dumps(raw))
    assert ride["cadence"] == 84 and "gap_speed" not in ride


def test_strava_api_and_garmin():
    api = {"average_cadence": 88.5, "suffer_score": 40, "max_speed": 5.1, "elev_high": 300}
    api["average_watts"] = None
    assert details.extras("strava", "Run", json.dumps(api)) == {
        "cadence": 177,
        "relative_effort": 40,
        "max_speed": 5.1,
        "elevation_high": 300,
    }
    g = summary(
        1,
        "2026-10-17T09:05:00",
        aerobicTrainingEffect=3.2,
        anaerobicTrainingEffect=0.8,
        trainingEffectLabel="TEMPO",
        activityTrainingLoad=142.6,
        vO2MaxValue=54.0,
        averageRunningCadenceInStepsPerMinute=171.3,
        avgStrideLength=112.0,  # cm
        avgGroundContactTime=241.0,
        hrTimeInZone_1=60.0,
        hrTimeInZone_2=600.5,
        hrTimeInZone_3=1500.0,
        differenceBodyBattery=-12,
        locationName="Kraków",
        calories=640,
    )
    x = details.extras("garmin", "Run", json.dumps(g))
    assert x["training_effect"] == 3.2 and x["anaerobic_effect"] == 0.8
    assert x["training_effect_label"] == "tempo"
    assert x["training_load"] == 142.6 and x["vo2max"] == 54 and x["cadence"] == 171.3
    assert x["stride_length"] == 1.12 and x["ground_contact"] == 241
    assert x["hr_zones"] == [60, 600, 1500, 0, 0]  # whole seconds
    assert x["body_battery"] == -12 and x["location"] == "Kraków" and x["calories"] == 640


def test_nothing_to_tell():
    assert details.extras("manual", "Run", None) == {}
    assert details.extras("garmin", "Run", None) == {}
    assert details.extras("archive", "Run", "not json") == {}
    assert details.extras("archive", "Run", "[1, 2]") == {}


def test_activity_endpoint_has_extras(client):
    client.post("/api/import?tz=Europe/Warsaw", content=CSV.encode())
    run = client.get("/api/activity/111").json()
    assert run["extras"] == {"relative_effort": 50, "max_speed": 4.1}
    assert "raw" not in run


def test_garmin_keeps_the_summary_and_fills_in_older_ones(app, gclient, fake_garmin):  # noqa: F811
    client = gclient
    fake_garmin.items = [summary(1, "2026-10-01T09:05:00", calories=500), summary(2, "2026-10-18T09:05:00")]
    connect(client)
    app.state.garmin.run_once()
    first = client.get(f"/api/activity/{garmin.ID_BASE + 9001}").json()
    assert first["extras"]["calories"] == 500

    # an activity fetched by an older version, without the summary, gets it with the next run (one older
    # than the days read again anyway)
    with app.state.db.connect() as conn:
        conn.execute("UPDATE activities SET raw = NULL WHERE id = ?", (garmin.ID_BASE + 9001,))
    fake_garmin.calls.clear()
    app.state.garmin.run_once()
    assert client.get(f"/api/activity/{garmin.ID_BASE + 9001}").json()["extras"]["calories"] == 500
    lists = [c for c in fake_garmin.calls if c[0] == "list"]
    fake_garmin.calls.clear()
    app.state.garmin.run_once()  # nothing missing any more: no extra list request
    assert len([c for c in fake_garmin.calls if c[0] == "list"]) == len(lists) - 1
