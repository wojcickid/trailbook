from tests.test_archive import CSV


def manual(**fields):
    return {
        "sport_type": "Run",
        "start": "2026-03-01T07:30",
        "tz": "Europe/Warsaw",
        "distance": 10000,
        "moving_time": 3000,
    } | fields


def archive_mode(client):
    assert client.post("/api/import?tz=Europe/Warsaw", content=CSV.encode()).status_code == 200


def test_activities_are_added_by_hand_only_with_an_archive(client):
    assert client.post("/api/activities/manual", json=manual()).status_code == 409
    client.post("/api/setup/demo")
    assert client.post("/api/activities/manual", json=manual()).status_code == 409


def test_add_edit_and_delete(client):
    archive_mode(client)
    first = client.post("/api/activities/manual", json=manual(name="Easy", average_heartrate=145)).json()[
        "id"
    ]
    second = client.post("/api/activities/manual", json=manual(start="2026-03-02T18:00")).json()["id"]
    assert first == -1 and second == -2  # negative ids never meet Strava ids

    act = client.get(f"/api/activity/{first}").json()
    assert act["source"] == "manual" and act["name"] == "Easy" and act["group"] == "run"
    assert act["start_date_local"] == "2026-03-01T07:30:00"
    assert act["elapsed_time"] == act["moving_time"] == 3000 and act["average_speed"] == 10000 / 3000
    assert client.get(f"/api/activity/{second}").json()["name"] == "Run"  # the sport when no name is given

    assert client.put(f"/api/activities/manual/{first}", json=manual(distance=12000)).status_code == 200
    assert client.get(f"/api/activity/{first}").json()["distance"] == 12000
    assert client.put("/api/activities/manual/111", json=manual()).status_code == 404  # not from the archive

    sources = client.get("/api/status").json()["sources"]
    assert sources["manual_count"] == 2 and sources["archive_count"] == 3
    assert sources["archive_until"] == "2026-01-02T19:00:00"
    assert sources["manual_from"][:10] == "2026-03-01" and sources["manual_to"][:10] == "2026-03-02"
    only_manual = client.get("/api/activities?source=manual").json()
    assert only_manual["total"] == 2 and {a["id"] for a in only_manual["items"]} == {first, second}

    client.post("/api/races", json={"activity_id": first})
    assert client.delete(f"/api/activities/manual/{first}").status_code == 200
    assert client.get("/api/races").json()["races"] == []  # the race marked on it goes too
    assert client.delete("/api/activities/manual/111").status_code == 404
    assert client.get("/api/status").json()["sources"]["manual_count"] == 1


def test_validation(client):
    archive_mode(client)
    post = lambda **f: client.post("/api/activities/manual", json=manual(**f))  # noqa: E731
    assert post(sport_type="Kitesurf").json()["detail"]["code"] == "sport"
    assert post(start="2999-01-01T10:00").json()["detail"]["code"] == "future"
    assert post(tz="Mars/Base").json()["detail"]["code"] == "date"
    assert post(start="1.03.2026").status_code == 422
    assert post(moving_time=0).status_code == 422
    assert post(distance=-1).status_code == 422
    assert post(average_heartrate=400).status_code == 422


def test_archive_import_replaces_activities_added_by_hand(client):
    archive_mode(client)
    add = lambda **f: client.post("/api/activities/manual", json=manual(**f)).json()["id"]  # noqa: E731
    race_day = add(
        sport_type="TrailRun", start="2025-07-06T18:00", distance=24000, name="Ridge"
    )  # the archive has 222
    lost_race = add(start="2025-08-01T08:00")  # nothing in the archive that day: kept
    gym_day = add(start="2026-01-02T20:00")  # the archive's last day has only a gym session: kept
    other = add(start="2024-09-28T18:00", distance=21000)  # a run that day, but 10 km: kept
    newer = add(start="2026-03-01T07:30")  # after the archive: kept
    client.post("/api/races", json={"activity_id": race_day})
    client.post("/api/races", json={"activity_id": lost_race, "name": "Lost"})

    result = client.post("/api/import?tz=Europe/Warsaw", content=CSV.encode()).json()
    assert result["manual_removed"] == 1 and result["races_moved"] == 1
    ids = {a["id"] for a in client.get("/api/activities").json()["items"]}
    assert ids == {111, 222, 333, lost_race, gym_day, other, newer} and race_day not in ids
    races = {r["name"]: r for r in client.get("/api/races").json()["races"]}
    assert races["Ridge"]["activity_id"] == 222 and races["Ridge"]["distance"] == 24100.0
    assert races["Lost"]["activity_id"] == lost_race  # its activity has no counterpart, so it stays
