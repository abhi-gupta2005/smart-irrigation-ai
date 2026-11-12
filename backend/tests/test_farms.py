"""Farm management: farms, fields, zones, crop records and user-level data isolation."""
from datetime import date, timedelta

from .conftest import make_crop_record, make_farm, make_field, make_zone

API = "/api/v1"


def test_farm_field_zone_crud(client, auth):
    farm = make_farm(client, auth)
    assert farm["latitude"] == 26.85 and farm["field_count"] == 0

    field = make_field(client, auth, farm["id"], soil_type="sandy_loam")
    record = make_crop_record(client, auth, field["id"], "tomato", days_ago=50)
    assert record["crop_name"] == "tomato" and record["growth_stage_source"] == "auto"
    assert record["current_growth_stage"] == "development" and record["days_after_planting"] == 50

    zone = make_zone(client, auth, field["id"])
    assert zone["crop_record_id"] == record["id"]  # active crop of the field is linked automatically
    # thresholds derived from soil type + crop (FAO-56) when not given
    assert 20 < zone["moisture_min_pct"] < zone["moisture_target_pct"] < 60

    detail = client.get(f"{API}/farms/{farm['id']}", headers=auth).json()
    assert detail["field_count"] == 1 and detail["zone_count"] == 1
    assert detail["fields"][0]["zones"][0]["id"] == zone["id"]
    assert detail["fields"][0]["crop_records"][0]["crop_name"] == "tomato"

    patched = client.patch(f"{API}/zones/{zone['id']}", headers=auth,
                           json={"moisture_min_pct": 25, "moisture_target_pct": 50, "baseline_daily_litres": 120})
    assert patched.status_code == 200 and patched.json()["baseline_daily_litres"] == 120
    bad = client.patch(f"{API}/zones/{zone['id']}", headers=auth, json={"moisture_min_pct": 70})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_thresholds"

    manual = client.patch(f"{API}/crops/records/{record['id']}", headers=auth, json={"growth_stage": "mid_season"})
    assert manual.json()["current_growth_stage"] == "mid_season"
    assert manual.json()["growth_stage_source"] == "manual"

    assert client.patch(f"{API}/farms/{farm['id']}", headers=auth, json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert client.delete(f"{API}/farms/{farm['id']}", headers=auth).status_code == 204
    assert client.get(f"{API}/zones", headers=auth).json() == []  # cascade


def test_validation_errors(client, auth):
    only_lat = client.post(f"{API}/farms", headers=auth, json={"name": "x", "latitude": 10})
    assert only_lat.status_code == 422
    assert client.post(f"{API}/farms", headers=auth, json={"name": "x", "latitude": 95, "longitude": 10}).status_code == 422
    assert client.post(f"{API}/farms", headers=auth, json={"name": "x", "timezone": "Nowhere/City"}).status_code == 400

    farm = make_farm(client, auth)
    assert client.post(f"{API}/fields", headers=auth,
                       json={"farm_id": farm["id"], "name": "f", "area_m2": -5}).status_code == 422
    assert client.post(f"{API}/fields", headers=auth,
                       json={"farm_id": farm["id"], "name": "f", "area_m2": 5, "soil_type": "chocolate"}).status_code == 422
    field = make_field(client, auth, farm["id"])
    crops = client.get(f"{API}/crops", headers=auth).json()
    assert len(crops) >= 14 and {"wheat", "rice", "tomato"} <= {c["name"] for c in crops}
    future = client.post(f"{API}/crops/records", headers=auth, json={
        "field_id": field["id"], "crop_id": crops[0]["id"],
        "planting_date": (date.today() + timedelta(days=3)).isoformat()})
    assert future.status_code == 400


def test_only_one_active_crop_per_field(client, auth):
    farm = make_farm(client, auth)
    field = make_field(client, auth, farm["id"])
    first = make_crop_record(client, auth, field["id"], "wheat", 100)
    second = make_crop_record(client, auth, field["id"], "maize", 10)
    records = {r["id"]: r for r in client.get(f"{API}/crops/records?field_id={field['id']}", headers=auth).json()}
    assert records[first["id"]]["is_active"] is False and records[second["id"]]["is_active"] is True


def test_users_cannot_see_or_change_each_others_data(client, auth, other_auth):
    farm = make_farm(client, auth)
    field = make_field(client, auth, farm["id"])
    zone = make_zone(client, auth, field["id"])

    assert client.get(f"{API}/farms", headers=other_auth).json() == []
    for method, url, body in [
        ("get", f"{API}/farms/{farm['id']}", None),
        ("patch", f"{API}/farms/{farm['id']}", {"name": "hacked"}),
        ("delete", f"{API}/farms/{farm['id']}", None),
        ("get", f"{API}/fields/{field['id']}", None),
        ("patch", f"{API}/zones/{zone['id']}", {"name": "hacked"}),
        ("get", f"{API}/farms/{farm['id']}/weather", None),
        ("get", f"{API}/irrigation/zones/{zone['id']}/state", None),
        ("post", f"{API}/irrigation/zones/{zone['id']}/start", {"duration_s": 30}),
        ("post", f"{API}/predictions/zones/{zone['id']}", None),
    ]:
        response = getattr(client, method)(url, headers=other_auth, **({"json": body} if body else {}))
        assert response.status_code == 404, (method, url, response.status_code)
    # creating children under someone else's parent is refused too
    assert client.post(f"{API}/fields", headers=other_auth,
                       json={"farm_id": farm["id"], "name": "x", "area_m2": 10}).status_code == 404
    assert client.post(f"{API}/zones", headers=other_auth,
                       json={"field_id": field["id"], "name": "x", "area_m2": 10}).status_code == 404
    assert client.post(f"{API}/devices", headers=other_auth,
                       json={"name": "x", "zone_id": zone["id"]}).status_code == 404
    assert client.get(f"{API}/farms/{farm['id']}", headers=auth).json()["name"] == "Green Acres"


def test_threshold_suggestion(client, auth):
    response = client.get(f"{API}/zones/suggest-thresholds?soil_type=clay&crop=rice", headers=auth)
    assert response.status_code == 200
    body = response.json()
    assert body["wilting_point_pct"] < body["moisture_min_pct"] < body["moisture_target_pct"]
    assert client.get(f"{API}/zones/suggest-thresholds?soil_type=lava", headers=auth).status_code == 400
