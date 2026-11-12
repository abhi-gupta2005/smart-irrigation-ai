"""End-to-end irrigation control through the API with a simulated controller:
command -> acknowledgement -> run -> completion, plus every safety interlock."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import Device, DeviceCommand, IrrigationEvent, IrrigationSchedule, Notification, Zone, utcnow
from app.repositories.device_repository import DeviceRepository
from app.services import command_service, ingestion_service, irrigation_service

from .conftest import Rig

API = "/api/v1/irrigation"


def start(rig: Rig, **body):
    return rig.client.post(f"{API}/zones/{rig.zone['id']}/start", headers=rig.headers, json=body)


def command(rig: Rig, command_id: str) -> dict:
    return rig.client.get(f"{API}/commands/{command_id}", headers=rig.headers).json()


def test_manual_irrigation_full_cycle(rig, db):
    response = start(rig, duration_s=60)
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["decision"]["approved"] and body["decision"]["litres"] == 8.0  # 60 s at 8 L/min
    assert body["command"]["status"] == "sent" and body["event"]["status"] == "requested"
    command_id = body["command"]["id"]

    rig.tick()  # device picks the command up and acknowledges it
    assert command(rig, command_id)["status"] == "accepted"
    state = rig.state()
    assert state["active_event"]["status"] == "running" and state["device"]["pump_on"] is True

    moisture_before = rig.sim.moisture
    rig.tick(seconds=30, steps=6)
    assert rig.sim.pump is True and rig.sim.flow > 7
    rig.tick(seconds=35, steps=7)  # past the 60 s duration
    assert rig.sim.pump is False

    done = command(rig, command_id)
    assert done["status"] == "completed" and done["result"]["reason"] == "duration"
    state = rig.state()
    assert state["active_event"] is None and state["device"]["pump_on"] is False
    event = state["last_event"]
    assert event["status"] == "completed" and event["trigger"] == "manual"
    assert 7.0 <= event["actual_litres"] <= 9.5 and 58 <= event["actual_duration_s"] <= 70
    assert event["is_simulated"] is True
    assert state["litres_today"] == round(event["actual_litres"], 1)
    assert rig.sim.moisture > moisture_before  # the simulated soil got wetter

    db.expire_all()
    types = {n.type for n in db.scalars(select(Notification))}
    assert {"irrigation_started", "irrigation_completed"} <= types


def test_manual_stop_ends_the_run_early(rig):
    command_id = start(rig, duration_s=300).json()["command"]["id"]
    rig.tick()
    rig.tick(seconds=20, steps=4)
    stop = rig.client.post(f"{API}/zones/{rig.zone['id']}/stop", headers=rig.headers)
    assert stop.status_code == 202
    rig.tick()
    assert rig.sim.pump is False
    assert command(rig, command_id)["result"]["reason"] == "command"
    event = rig.state()["last_event"]
    assert event["status"] == "completed" and event["stop_reason"] == "command"
    assert event["actual_litres"] < 5


def test_volume_limit_stops_the_pump(rig):
    start(rig, litres=4)
    rig.tick()
    rig.tick(seconds=60, steps=12)
    event = rig.state()["last_event"]
    assert event["stop_reason"] == "volume" and 4.0 <= event["actual_litres"] <= 5.0


def test_low_tank_is_blocked_by_the_cloud_safety_engine(rig):
    rig.sim.inject(tank_level=8.0)
    rig.tick()
    response = start(rig, duration_s=60)
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "safety_blocked"
    failed = [c["name"] for c in body["decision"]["checks"] if not c["passed"] and c["blocking"]]
    assert failed == ["tank_level"]
    assert rig.state()["last_event"] is None  # nothing was sent to the device


def test_device_refuses_unsafe_command_even_if_the_cloud_check_is_bypassed(rig, db):
    """Defence in depth: issue a pump_on directly (skipping the decision engine). The controller's
    own rule must still reject it."""
    rig.sim.inject(tank_level=5.0)
    device = db.scalar(select(Device))
    cmd = command_service.issue_command(db, device, "pump_on", params={"duration_s": 60, "max_litres": 10})
    rig.tick()
    db.refresh(cmd)
    assert cmd.status == "rejected" and cmd.reason == "tank_low"
    assert rig.sim.pump is False
    db.expire_all()
    assert db.scalar(select(Notification).where(Notification.type == "irrigation_blocked")) is not None


def test_device_clamps_duration_and_volume_to_its_local_limits(rig, db):
    device = db.scalar(select(Device))
    command_service.issue_command(db, device, "pump_on", params={"duration_s": 99999, "max_litres": 99999})
    rig.tick()
    run = rig.sim._run
    assert run["duration"] <= 600 and run["max_litres"] <= 60  # zone limits mirrored by set_config


def test_tank_running_low_during_a_run_stops_the_pump(rig, db):
    start(rig, duration_s=300)
    rig.tick()
    rig.tick(seconds=10, steps=2)
    rig.sim.inject(tank_level=10.0)
    rig.tick(seconds=5)
    assert rig.sim.pump is False
    event = rig.state()["last_event"]
    assert event["status"] == "aborted" and event["stop_reason"] == "tank_low"
    db.expire_all()
    assert db.scalar(select(Notification).where(Notification.type == "tank_empty")) is not None


def test_dry_run_protection(rig, db):
    start(rig, duration_s=300)
    rig.tick()
    rig.sim.inject(flow_blocked=True)
    rig.tick(seconds=15, steps=5)
    assert rig.sim.pump is False
    event = rig.state()["last_event"]
    assert event["status"] == "aborted" and event["stop_reason"] == "dry_run"
    db.expire_all()
    alert = db.scalar(select(Notification).where(Notification.type == "pump_malfunction"))
    assert alert is not None and alert.severity == "critical"


def test_emergency_stop_latches_until_cleared(rig):
    start(rig, duration_s=300)
    rig.tick()
    assert rig.sim.pump is True
    estop = rig.client.post(f"{API}/zones/{rig.zone['id']}/emergency-stop", headers=rig.headers)
    assert estop.status_code == 202 and estop.json()["estop_active"] is True
    rig.tick()
    assert rig.sim.pump is False and rig.sim.estop is True
    assert rig.state()["last_event"]["stop_reason"] == "estop"

    blocked = start(rig, duration_s=30)
    assert blocked.status_code == 409
    assert "emergency_stop" in [c["name"] for c in blocked.json()["decision"]["checks"] if not c["passed"]]

    clear = rig.client.post(f"{API}/zones/{rig.zone['id']}/clear-emergency-stop", headers=rig.headers)
    assert clear.status_code == 202
    rig.tick()
    assert rig.sim.estop is False and rig.state()["device"]["estop_active"] is False
    assert start(rig, duration_s=30).status_code == 202


def test_second_start_while_running_is_blocked(rig):
    assert start(rig, duration_s=120).status_code == 202
    rig.tick()
    again = start(rig, duration_s=30)
    assert again.status_code == 409
    assert "no_active_irrigation" in [c["name"] for c in again.json()["decision"]["checks"] if not c["passed"]]


def test_daily_water_limit_is_enforced(client, auth):
    rig = Rig(client, auth, max_daily_litres=10, max_litres_per_event=8)
    start(rig, litres=8)
    rig.tick()
    rig.tick(seconds=90, steps=18)
    assert rig.state()["litres_today"] >= 8
    second = start(rig, litres=8)  # only ~2 L left today
    assert second.status_code == 202 and second.json()["decision"]["litres"] <= 2.0
    rig.tick()
    rig.tick(seconds=60, steps=12)
    third = start(rig, litres=8)
    assert third.status_code == 409
    assert "daily_water_limit" in [c["name"] for c in third.json()["decision"]["checks"] if not c["passed"]]


def test_unacknowledged_command_expires(rig, db):
    from app.simulator.manager import get_simulator

    get_simulator().detach(rig.device["device_uid"])  # device vanished: nothing can carry the command
    response = start(rig, duration_s=60)
    assert response.status_code == 409  # unreachable device is blocked up front
    assert "device_online" in [c["name"] for c in response.json()["decision"]["checks"] if not c["passed"]]

    # A command that was sent but never acknowledged is expired by the worker.
    device = db.scalar(select(Device))
    cmd = DeviceCommand(device_id=device.id, zone_id=device.zone_id, command_type="pump_on", status="sent",
                        payload={"duration_s": 60}, expires_at=utcnow() - timedelta(seconds=5))
    event = IrrigationEvent(zone_id=device.zone_id, device_id=device.id, trigger="manual", status="requested")
    db.add_all([cmd, event])
    db.flush()
    event.command_id = cmd.id
    db.commit()
    assert ingestion_service.expire_commands(db) == 1
    db.commit()
    db.refresh(cmd)
    db.refresh(event)
    assert cmd.status == "expired" and event.status == "failed" and event.stop_reason == "no_acknowledgement"


def test_mode_switch_and_schedules(rig, db):
    zone_id = rig.zone["id"]
    assert rig.client.put(f"{API}/zones/{zone_id}/mode", headers=rig.headers,
                          json={"mode": "scheduled"}).json()["irrigation_mode"] == "scheduled"
    assert rig.client.put(f"{API}/zones/{zone_id}/mode", headers=rig.headers, json={"mode": "x"}).status_code == 422

    too_long = rig.client.post(f"{API}/schedules", headers=rig.headers, json={
        "zone_id": zone_id, "days_of_week": [0], "start_time": "06:00", "duration_s": 5000})
    assert too_long.status_code == 400
    created = rig.client.post(f"{API}/schedules", headers=rig.headers, json={
        "zone_id": zone_id, "name": "Morning", "days_of_week": [0, 1, 2, 3, 4, 5, 6], "start_time": "06:00",
        "duration_s": 45})
    assert created.status_code == 201 and created.json()["start_time"] == "06:00"

    schedule = db.scalar(select(IrrigationSchedule))
    farm_now = datetime(2026, 11, 12, 0, 31, tzinfo=timezone.utc)  # 06:01 in Asia/Kolkata
    assert irrigation_service.run_due_schedules(db, farm_now - timedelta(hours=2)) == 0  # not yet due
    assert irrigation_service.run_due_schedules(db, farm_now) == 1
    assert irrigation_service.run_due_schedules(db, farm_now + timedelta(minutes=1)) == 0  # once per day
    rig.tick()
    event = rig.state()["active_event"]
    assert event["trigger"] == "scheduled" and event["planned_duration_s"] == 45
    db.refresh(schedule)
    assert schedule.last_run_at is not None

    listed = rig.client.get(f"{API}/schedules?zone_id={zone_id}", headers=rig.headers).json()
    patched = rig.client.patch(f"{API}/schedules/{listed[0]['id']}", headers=rig.headers, json={"enabled": False})
    assert patched.json()["enabled"] is False
    assert rig.client.delete(f"{API}/schedules/{listed[0]['id']}", headers=rig.headers).status_code == 204


def test_schedule_is_ignored_unless_zone_is_in_scheduled_mode(rig, db):
    rig.client.post(f"{API}/schedules", headers=rig.headers, json={
        "zone_id": rig.zone["id"], "days_of_week": [0, 1, 2, 3, 4, 5, 6], "start_time": "06:00", "duration_s": 45})
    assert irrigation_service.run_due_schedules(db, datetime(2026, 11, 12, 0, 31, tzinfo=timezone.utc)) == 0


def test_zone_limits_are_synced_to_the_device(rig, db):
    rig.tick()
    assert rig.sim.cfg["max_duration_s"] == 600 and rig.sim.cfg["max_litres"] == 60
    rig.client.patch(f"/api/v1/zones/{rig.zone['id']}", headers=rig.headers,
                     json={"max_duration_s": 120, "min_tank_level_pct": 30})
    rig.tick()
    assert rig.sim.cfg["max_duration_s"] == 120 and rig.sim.cfg["min_tank_pct"] == 30
    device = db.scalar(select(Device))
    kinds = [c.command_type for c in db.scalars(select(DeviceCommand).where(DeviceCommand.device_id == device.id))]
    assert "set_config" in kinds


def test_events_listing_and_command_ownership(rig, other_auth):
    command_id = start(rig, duration_s=30).json()["command"]["id"]
    rig.tick()
    rig.tick(seconds=40, steps=8)
    events = rig.client.get(f"{API}/events?zone_id={rig.zone['id']}", headers=rig.headers).json()
    assert len(events) == 1 and events[0]["decision"]["trigger"] == "manual"
    assert rig.client.get(f"{API}/commands/{command_id}", headers=other_auth).status_code == 404
    assert rig.client.get(f"{API}/events", headers=other_auth).json() == []
