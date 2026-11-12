"""Dashboard, analytics, exports and notifications."""
import csv
import io
from datetime import timedelta

from sqlalchemy import select

from app.models import IrrigationEvent, Notification, Zone, utcnow
from app.services.notification_service import notify

from .conftest import Rig, make_farm

API = "/api/v1"


def irrigate(rig: Rig, seconds: int = 30):
    response = rig.client.post(f"{API}/irrigation/zones/{rig.zone['id']}/start", headers=rig.headers,
                               json={"duration_s": seconds})
    assert response.status_code == 202, response.text
    rig.tick()
    rig.tick(seconds=seconds + 10, steps=(seconds + 10) // 5)


def test_dashboard_reflects_backend_state(client, auth):
    empty = client.get(f"{API}/analytics/dashboard", headers=auth).json()
    assert empty["counts"] == {"farms": 0, "fields": 0, "zones": 0, "devices": 0, "devices_online": 0}
    assert empty["zones"] == [] and empty["contains_simulated_data"] is False

    rig = Rig(client, auth)
    irrigate(rig)
    dash = client.get(f"{API}/analytics/dashboard", headers=auth).json()
    assert dash["counts"] == {"farms": 1, "fields": 1, "zones": 1, "devices": 1, "devices_online": 1}
    card = dash["zones"][0]
    assert card["zone_name"] == "Zone A" and card["crop"] == "wheat" and card["device_status"] == "online"
    assert card["soil_moisture_pct"] is not None and card["tank_level_pct"] is not None
    assert card["is_simulated"] is True and card["pump_on"] is False
    assert 3.0 <= card["litres_today"] <= 5.5 and dash["water"]["litres_today"] == card["litres_today"]
    assert dash["water"]["events_7d"] == 1
    assert dash["weather"][0]["available"] is False and dash["weather"][0]["has_location"] is True
    assert dash["unread_notifications"] >= 2


def test_analytics_summary_and_exports(client, auth):
    rig = Rig(client, auth)
    irrigate(rig, 30)
    irrigate(rig, 20)
    summary = client.get(f"{API}/analytics/summary?zone_id={rig.zone['id']}", headers=auth).json()
    usage = summary["water_usage"]
    assert usage["total_events"] == 2 and 5.5 <= usage["total_litres"] <= 9.0
    assert usage["by_trigger"].keys() == {"manual"} and usage["contains_simulated_data"] is True
    assert len(usage["periods"]) == 8 and usage["periods"][-1]["events"] == 2  # dense daily axis
    assert summary["pump_runtime_s"] >= 48
    assert summary["irrigation_frequency"]["events"] == 2
    assert summary["sensor_trends"]["points"] and summary["sensor_trends"]["contains_simulated_data"]
    assert summary["predicted_vs_actual"]["events"] == [] and summary["predicted_vs_actual"]["note"]

    for group in ("week", "month"):
        grouped = client.get(f"{API}/analytics/water-usage?group_by={group}", headers=auth).json()
        assert grouped["total_events"] == 2 and len(grouped["periods"]) == 1

    history = client.get(f"{API}/sensors/history?zone_id={rig.zone['id']}&bucket=raw", headers=auth).json()
    assert history["bucket"] == "raw" and len(history["points"]) >= 10
    assert history["points"][-1]["soil_moisture_pct"] is not None

    readings = client.get(f"{API}/analytics/export/csv?dataset=sensor_readings", headers=auth)
    assert readings.status_code == 200 and readings.headers["content-type"].startswith("text/csv")
    assert "attachment" in readings.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(readings.text)))
    assert len(rows) >= 10 and rows[0]["is_simulated"] == "True" and rows[0]["device"].startswith("esp32-")
    events = list(csv.DictReader(io.StringIO(
        client.get(f"{API}/analytics/export/csv?dataset=irrigation_events", headers=auth).text)))
    assert len(events) == 2 and events[0]["trigger"] == "manual" and float(events[0]["actual_litres"]) > 0
    assert client.get(f"{API}/analytics/export/csv?dataset=water_usage", headers=auth).status_code == 200
    assert client.get(f"{API}/analytics/export/csv?dataset=nope", headers=auth).status_code == 400

    pdf = client.get(f"{API}/analytics/export/pdf?zone_id={rig.zone['id']}", headers=auth)
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF") and len(pdf.content) > 2500


def test_water_savings_only_with_a_valid_baseline(client, auth, db):
    rig = Rig(client, auth)
    irrigate(rig)
    url = f"{API}/analytics/water-savings?zone_id={rig.zone['id']}"
    no_baseline = client.get(url, headers=auth).json()[0]
    assert no_baseline["available"] is False and "baseline" in no_baseline["reason"].lower()

    client.patch(f"{API}/zones/{rig.zone['id']}", headers=auth, json={"baseline_daily_litres": 40})
    simulated = client.get(url, headers=auth).json()[0]
    assert simulated["available"] is False and "simulated" in simulated["reason"]

    short = client.get(url + f"&start={(utcnow() - timedelta(days=2)).isoformat().replace('+', '%2B')}",
                       headers=auth).json()[0]
    assert short["available"] is False and "7 days" in short["reason"]

    # Real (non-simulated) events with a baseline -> a saving can be stated.
    for event in db.scalars(select(IrrigationEvent)):
        event.is_simulated = False
        event.actual_litres = 300.0
    db.commit()
    real = client.get(url, headers=auth).json()[0]
    assert real["available"] is True and real["days"] == 30
    assert real["baseline_litres"] == 1200 and real["actual_litres"] == 300
    assert real["saved_litres"] == 900 and real["saved_pct"] == 75.0


def test_notifications_api_and_preferences(client, auth, other_auth, db):
    rig = Rig(client, auth)
    irrigate(rig)
    items = client.get(f"{API}/notifications", headers=auth).json()
    types = [n["type"] for n in items]
    assert "irrigation_completed" in types and "irrigation_started" in types
    unread = client.get(f"{API}/notifications/unread-count", headers=auth).json()["unread"]
    assert unread == len(items)
    assert client.get(f"{API}/notifications", headers=other_auth).json() == []

    first = items[0]
    assert client.post(f"{API}/notifications/{first['id']}/read", headers=auth).json()["is_read"] is True
    assert client.post(f"{API}/notifications/{first['id']}/read", headers=other_auth).status_code == 404
    assert client.get(f"{API}/notifications/unread-count", headers=auth).json()["unread"] == unread - 1
    assert len(client.get(f"{API}/notifications?unread_only=true", headers=auth).json()) == unread - 1
    assert client.post(f"{API}/notifications/read-all", headers=auth).json()["unread"] == 0
    assert client.delete(f"{API}/notifications/{first['id']}", headers=auth).status_code == 204

    # switching a type off stops new in-app notifications of that type
    client.put(f"{API}/auth/settings", headers=auth, json={
        "notification_prefs": {"irrigation_started": {"in_app": False, "email": False},
                               "irrigation_completed": {"in_app": False, "email": False}}})
    before = db.scalar(select(Notification.id).where(Notification.type == "irrigation_started"))
    irrigate(rig, 20)
    db.expire_all()
    started = list(db.scalars(select(Notification).where(Notification.type == "irrigation_started")))
    assert [n.id for n in started] == [before]


def test_email_notifications_need_the_master_switch_and_smtp(client, auth, db):
    from app.models import User
    from app.services import email_service

    farm = make_farm(client, auth)
    user = db.scalar(select(User))
    email_service.outbox.clear()
    notify(db, user_id=user.id, type="tank_empty", title="Tank empty", severity="critical")
    db.commit()
    assert not email_service.outbox  # e-mail notifications are off by default

    client.put(f"{API}/auth/settings", headers=auth, json={"email_notifications": True})
    note = notify(db, user_id=user.id, type="tank_empty", title="Tank empty again", severity="critical")
    db.commit()
    assert email_service.outbox and email_service.outbox[-1].delivered is False  # no SMTP server configured
    assert note.emailed_at is None  # never claims an e-mail was delivered
    assert farm["id"]
