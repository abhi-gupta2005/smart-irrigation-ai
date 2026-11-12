"""Device registration, credentials and MQTT message ingestion."""
import base64
import hashlib
import json
import time
from datetime import timedelta

from sqlalchemy import select

from app.models import Device, Notification, SensorReading, utcnow
from app.mqtt import topics
from app.mqtt.handlers import dispatch_message
from app.security import device_auth
from app.services import ingestion_service

from .conftest import Rig, make_device, make_farm, make_field, make_zone

API = "/api/v1"


def publish(uid: str, kind: str, payload) -> bool:
    raw = payload if isinstance(payload, (bytes, str)) else json.dumps(payload)
    return dispatch_message(topics.topic_for(uid, kind), raw)


def telemetry(uid: str, **overrides) -> dict:
    payload = {"v": 1, "device_id": uid, "ts": int(time.time()), "seq": 1, "soil_moisture": 42.5,
               "temperature": 28.1, "humidity": 55.0, "light": 21000, "rain": False, "flow_lpm": 0.0,
               "total_litres": 12.5, "tank_level": 76.0, "pump": False, "valve": False}
    payload.update(overrides)
    return payload


def real_device(client, auth):
    farm = make_farm(client, auth)
    field = make_field(client, auth, farm["id"])
    zone = make_zone(client, auth, field["id"], moisture_min_pct=30, moisture_target_pct=55)
    creds = make_device(client, auth, zone["id"], simulated=False)
    return creds, zone


def notifications(db, type_):
    db.expire_all()
    return list(db.scalars(select(Notification).where(Notification.type == type_)))


def test_registration_returns_secret_once_and_stores_only_a_hash(client, auth, db):
    creds, zone = real_device(client, auth)
    uid, secret = creds["device"]["device_uid"], creds["device_secret"]
    assert uid.startswith("esp32-") and len(secret) >= 40
    assert creds["mqtt"]["username"] == uid
    assert creds["mqtt"]["topics"]["telemetry"] == f"smartirrigation/{uid}/telemetry"
    assert creds["firmware_config"]["ZONE_ID"] == zone["id"]

    row = db.scalar(select(Device).where(Device.device_uid == uid))
    assert secret not in row.secret_hash and device_auth.verify_device_secret(secret, row.secret_hash)
    listed = client.get(f"{API}/devices", headers=auth).json()
    assert "device_secret" not in listed[0] and "secret_hash" not in listed[0]
    assert listed[0]["status"] == "unknown" and listed[0]["is_simulated"] is False

    rotated = client.post(f"{API}/devices/{row.id}/rotate-secret", headers=auth).json()
    assert rotated["device_secret"] != secret


def test_mosquitto_password_hash_format(tmp_path):
    line = device_auth.mosquitto_password_hash("s3cret")
    _, version, iterations, salt, digest = line.split("$")
    assert version == "7" and int(iterations) == 101
    expected = hashlib.pbkdf2_hmac("sha512", b"s3cret", base64.b64decode(salt), 101, dklen=64)
    assert base64.b64decode(digest) == expected

    passwd = tmp_path / "passwd"
    device_auth.upsert_mosquitto_user(passwd, "esp32-a", "one")
    device_auth.upsert_mosquitto_user(passwd, "esp32-b", "two")
    device_auth.upsert_mosquitto_user(passwd, "esp32-a", "three")  # replace, not duplicate
    lines = passwd.read_text().strip().splitlines()
    assert sorted(ln.split(":")[0] for ln in lines) == ["esp32-a", "esp32-b"]
    device_auth.upsert_mosquitto_user(passwd, "esp32-a", None)
    assert passwd.read_text().strip().split(":")[0] == "esp32-b"


def test_telemetry_is_stored_and_marks_the_device_online(client, auth, db):
    creds, zone = real_device(client, auth)
    uid = creds["device"]["device_uid"]
    assert publish(uid, "telemetry", telemetry(uid)) is True

    reading = db.scalar(select(SensorReading))
    assert reading.soil_moisture_pct == 42.5 and reading.tank_level_pct == 76.0
    assert reading.zone_id is not None and reading.is_simulated is False and reading.is_buffered is False
    device = client.get(f"{API}/devices", headers=auth).json()[0]
    assert device["status"] == "online" and device["last_seen_at"]

    live = client.get(f"{API}/sensors/latest", headers=auth).json()[0]
    assert live["reading"]["soil_moisture_pct"] == 42.5 and live["stale"] is False
    assert {i["sensor"]: i["status"] for i in live["indicators"]}["soil_moisture_pct"] == "ok"


def test_invalid_messages_are_rejected(client, auth, db):
    creds, _ = real_device(client, auth)
    uid = creds["device"]["device_uid"]
    assert publish(uid, "telemetry", "{not json") is False
    assert publish(uid, "telemetry", {"soil_moisture": 40}) is False  # device_id missing
    assert publish(uid, "telemetry", telemetry("esp32-someoneelse")) is False  # body != topic
    assert publish("esp32-unknown1", "telemetry", telemetry("esp32-unknown1")) is False  # not registered
    assert dispatch_message("othertopic/x/telemetry", "{}") is False
    assert publish(uid, "telemetry", json.dumps(telemetry(uid, pad="x" * 5000))) is False  # oversized
    assert publish(uid, "ack", {"device_id": uid, "command_id": "not-a-uuid", "status": "accepted"}) is False
    assert db.scalar(select(SensorReading)) is None


def test_out_of_range_values_are_stored_as_null_and_reported(client, auth, db):
    creds, _ = real_device(client, auth)
    uid = creds["device"]["device_uid"]
    assert publish(uid, "telemetry", telemetry(uid, soil_moisture=140.0, temperature=-127.0, humidity="NaN"))
    reading = db.scalar(select(SensorReading))
    assert reading.soil_moisture_pct is None and reading.temperature_c is None and reading.humidity_pct is None
    assert reading.tank_level_pct == 76.0  # the valid values of the same message are kept
    alerts = notifications(db, "sensor_failure")
    assert len(alerts) == 1 and "soil_moisture" in alerts[0].message


def test_duplicates_and_buffered_replays(client, auth, db):
    creds, _ = real_device(client, auth)
    uid = creds["device"]["device_uid"]
    message = telemetry(uid, seq=7)
    assert publish(uid, "telemetry", message) and publish(uid, "telemetry", message)  # QoS 1 redelivery
    old = telemetry(uid, seq=3, ts=int(time.time()) - 3600, buffered=True, soil_moisture=10.0)
    assert publish(uid, "telemetry", old)
    db.expire_all()
    rows = list(db.scalars(select(SensorReading).order_by(SensorReading.recorded_at)))
    assert len(rows) == 2 and rows[0].is_buffered is True
    assert notifications(db, "low_soil_moisture") == []  # replayed history does not raise live alerts

    unsynced = telemetry(uid, seq=9, ts=0)  # device clock not set: server time is used
    assert publish(uid, "telemetry", unsynced)
    db.expire_all()
    newest = db.scalar(select(SensorReading).where(SensorReading.seq == 9))
    assert abs((utcnow() - newest.recorded_at).total_seconds()) < 5


def test_reading_alerts_with_cooldown(client, auth, db):
    creds, _ = real_device(client, auth)
    uid = creds["device"]["device_uid"]
    for seq in (1, 2, 3):
        publish(uid, "telemetry", telemetry(uid, seq=seq, soil_moisture=18.0, tank_level=6.0, temperature=44.0))
    assert len(notifications(db, "low_soil_moisture")) == 1  # cool-down prevents alert storms
    assert len(notifications(db, "tank_empty")) == 1 and notifications(db, "tank_empty")[0].severity == "critical"
    assert len(notifications(db, "high_temperature")) == 1

    for seq in (4, 5):  # pump on but no flow on two consecutive readings
        publish(uid, "telemetry", telemetry(uid, seq=seq, pump=True, flow_lpm=0.0))
    assert len(notifications(db, "pump_malfunction")) == 1
    for seq in (6, 7):  # flow while the pump is off
        publish(uid, "telemetry", telemetry(uid, seq=seq, pump=False, flow_lpm=2.4))
    assert len(notifications(db, "abnormal_flow")) == 1


def test_status_messages_last_will_and_sensor_faults(client, auth, db):
    creds, _ = real_device(client, auth)
    uid = creds["device"]["device_uid"]
    assert publish(uid, "status", {"device_id": uid, "state": "online", "fw": "1.0.0", "ip": "192.168.1.50",
                                   "rssi": -61, "uptime_s": 120, "mode": "cloud", "estop": False,
                                   "sensors": {"soil": "ok", "dht": "fault", "tank": "ok"}})
    device = client.get(f"{API}/devices", headers=auth).json()[0]
    assert device["status"] == "online" and device["firmware_version"] == "1.0.0" and device["rssi"] == -61
    assert device["sensor_health"]["dht"] == "fault"
    assert len(notifications(db, "sensor_failure")) == 1

    assert publish(uid, "status", {"device_id": uid, "state": "offline"})  # broker last-will
    device = client.get(f"{API}/devices", headers=auth).json()[0]
    assert device["status"] == "offline"
    assert len(notifications(db, "device_offline")) == 1

    diagnostics = client.get(f"{API}/devices/{device['id']}/diagnostics", headers=auth).json()
    checks = {i["check"]: i["status"] for i in diagnostics["items"]}
    assert checks["Connectivity"] == "problem" and checks["Sensors"] == "problem"
    alerts = client.get(f"{API}/devices/{device['id']}/alerts", headers=auth).json()
    assert {a["type"] for a in alerts} >= {"device_offline", "sensor_failure"}


def test_offline_detection_worker(client, auth, db):
    creds, _ = real_device(client, auth)
    uid = creds["device"]["device_uid"]
    publish(uid, "telemetry", telemetry(uid))
    device = db.scalar(select(Device).where(Device.device_uid == uid))
    assert ingestion_service.detect_offline_devices(db) == 0
    device.last_seen_at = utcnow() - timedelta(minutes=10)
    db.commit()
    assert ingestion_service.detect_offline_devices(db) == 1
    db.commit()
    db.refresh(device)
    assert device.status == "offline"
    publish(uid, "telemetry", telemetry(uid, seq=2))  # comes back
    db.refresh(device)
    assert device.status == "online"


def test_local_failsafe_irrigation_reported_by_the_device_is_recorded(client, auth, db):
    creds, zone = real_device(client, auth)
    uid = creds["device"]["device_uid"]
    publish(uid, "alerts", {"device_id": uid, "code": "LOCAL_IRRIGATION_START", "severity": "warning",
                            "message": "offline rule"})
    publish(uid, "alerts", {"device_id": uid, "code": "LOCAL_IRRIGATION_END", "severity": "info",
                            "message": "done", "litres": 11.5, "duration_s": 90})
    events = client.get(f"{API}/irrigation/events?zone_id={zone['id']}", headers=auth).json()
    assert len(events) == 1
    assert events[0]["trigger"] == "local_failsafe" and events[0]["status"] == "completed"
    assert events[0]["actual_litres"] == 11.5 and events[0]["actual_duration_s"] == 90


def test_simulated_devices_are_always_labelled(client, auth, db):
    rig = Rig(client, auth)
    reading = db.scalar(select(SensorReading))
    assert reading.is_simulated is True
    assert rig.device["is_simulated"] is True
    live = client.get(f"{API}/sensors/latest", headers=auth).json()[0]
    assert live["device"]["is_simulated"] is True and live["reading"]["is_simulated"] is True
    assert client.get(f"{API}/analytics/dashboard", headers=auth).json()["contains_simulated_data"] is True
