"""End-to-end tests over a real Mosquitto broker: TLS, per-device credentials, topic ACL,
telemetry ingestion, command / acknowledgement round trip and Last-Will handling."""
from __future__ import annotations

import json
import ssl
import sys
import threading
import time
from datetime import date, timedelta

import paho.mqtt.client as mqtt
import pytest
from conftest import ROOT, wait_for

sys.path.insert(0, str(ROOT / "tests" / "simulator"))
from esp32_simulator import MqttSimulatedDevice  # noqa: E402

API = "/api/v1"


@pytest.fixture(scope="module")
def stack(broker):
    from fastapi.testclient import TestClient

    from app.db import session as db_session
    from app.main import app
    from app.models import Base
    from app.mqtt.bus import get_bus

    Base.metadata.drop_all(db_session.engine)
    Base.metadata.create_all(db_session.engine)
    with TestClient(app) as client:  # the application lifespan connects the backend to the broker
        assert wait_for(lambda: get_bus().mqtt_connected, 15), "backend could not connect to the broker over TLS"
        tokens = client.post(f"{API}/auth/register", json={"email": "mqtt@example.com",
                                                           "password": "Str0ng-Passw0rd!"}).json()["tokens"]
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        farm = client.post(f"{API}/farms", headers=headers, json={"name": "MQTT farm"}).json()
        field = client.post(f"{API}/fields", headers=headers,
                            json={"farm_id": farm["id"], "name": "F", "area_m2": 200}).json()
        crop_id = next(c["id"] for c in client.get(f"{API}/crops", headers=headers).json() if c["name"] == "maize")
        client.post(f"{API}/crops/records", headers=headers, json={
            "field_id": field["id"], "crop_id": crop_id,
            "planting_date": (date.today() - timedelta(days=30)).isoformat()})
        yield {"client": client, "headers": headers, "farm": farm, "field": field, "broker": broker}


def add_device(stack, name: str) -> dict:
    """Create a zone + a real (non built-in) device; the backend writes its broker credentials."""
    client, headers = stack["client"], stack["headers"]
    zone = client.post(f"{API}/zones", headers=headers, json={
        "field_id": stack["field"]["id"], "name": f"Zone {name}", "area_m2": 40, "min_interval_minutes": 0}).json()
    creds = client.post(f"{API}/devices", headers=headers, json={"name": name, "zone_id": zone["id"]}).json()
    assert "password file updated" in creds["broker_sync"]
    stack["broker"].reload()
    return {"uid": creds["device"]["device_uid"], "id": creds["device"]["id"], "secret": creds["device_secret"],
            "zone": zone}


def connect_sim(stack, device: dict, **kwargs) -> MqttSimulatedDevice:
    broker = stack["broker"]
    sim = MqttSimulatedDevice(device["uid"], device["secret"], "localhost", broker.port, ca_cert=str(broker.ca),
                              farm_id=stack["farm"]["id"], zone_id=device["zone"]["id"], area_m2=40,
                              interval_s=0.5, **kwargs)
    assert sim.start(10), f"simulated device could not connect: {sim.connect_error}"
    return sim


def api_device(stack, device: dict) -> dict:
    return stack["client"].get(f"{API}/devices/{device['id']}", headers=stack["headers"]).json()


def try_connect(port: int, *, username=None, password=None, ca=None, tls=True, client_id="probe") -> tuple[bool, str]:
    """Attempt an MQTT connection; returns (connected, reason)."""
    result = {"ok": False, "reason": "timeout"}
    done = threading.Event()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    if username:
        client.username_pw_set(username, password)
    if tls:
        client.tls_set_context(ssl.create_default_context(cafile=ca))

    def on_connect(c, userdata, flags, reason_code, properties=None):
        result.update(ok=not reason_code.is_failure, reason=str(reason_code))
        done.set()

    client.on_connect = on_connect
    try:
        client.connect("localhost", port, keepalive=10)
    except (ssl.SSLError, OSError) as exc:
        return False, f"{exc.__class__.__name__}"
    client.loop_start()
    done.wait(4)
    client.loop_stop()
    try:
        client.disconnect()
    except Exception:
        pass
    return result["ok"], result["reason"]


def test_telemetry_reaches_the_database_over_tls(stack):
    device = add_device(stack, "telemetry")
    assert api_device(stack, device)["status"] == "unknown"
    sim = connect_sim(stack, device)
    try:
        sim.device.inject(soil_moisture=37.0, tank_level=66.0, rain=False)
        payload = sim.device.tick()
        client, headers = stack["client"], stack["headers"]

        def reading():
            rows = client.get(f"{API}/sensors/latest?zone_id={device['zone']['id']}", headers=headers).json()
            return rows[0]["reading"] if rows and rows[0]["reading"] else None

        stored = wait_for(reading)
        assert stored, "telemetry published over MQTT was not stored"
        assert stored["soil_moisture_pct"] == payload["soil_moisture"] and stored["tank_level_pct"] == 66.0
        assert stored["is_simulated"] is True  # the simulator's "sim": true flag is preserved end to end
        info = wait_for(lambda: api_device(stack, device) if api_device(stack, device)["status"] == "online" else None)
        assert info and info["firmware_version"] == "sim-1.0.0" and info["sensor_health"]["soil"] == "ok"
    finally:
        sim.stop()


def test_irrigation_command_round_trip(stack):
    device = add_device(stack, "pump")
    sim = connect_sim(stack, device)
    sim.device.inject(soil_moisture=30.0, tank_level=90.0, rain=False)
    sim.start_ticking()
    client, headers, zone_id = stack["client"], stack["headers"], device["zone"]["id"]
    try:
        assert wait_for(lambda: api_device(stack, device)["status"] == "online")
        # limits were pushed to the device as soon as it came online (set_config over MQTT)
        assert wait_for(lambda: sim.device.cfg["max_litres"] == 150.0 and sim.device.cfg["max_duration_s"] == 900.0)

        response = client.post(f"{API}/irrigation/zones/{zone_id}/start", headers=headers, json={"duration_s": 5})
        assert response.status_code == 202, response.text
        command_id = response.json()["command"]["id"]

        def command():
            return client.get(f"{API}/irrigation/commands/{command_id}", headers=headers).json()

        assert wait_for(lambda: command()["status"] in ("accepted", "completed")), command()
        assert wait_for(lambda: sim.device.pump or command()["status"] == "completed")
        assert wait_for(lambda: command()["status"] == "completed", 20), command()
        assert command()["result"]["reason"] == "duration"

        state = client.get(f"{API}/irrigation/zones/{zone_id}/state", headers=headers).json()
        event = state["last_event"]
        assert event["status"] == "completed" and event["trigger"] == "manual"
        assert 0.3 <= event["actual_litres"] <= 1.2  # ~5 s at 8 L/min
        assert state["device"]["pump_on"] is False and sim.device.pump is False

        # the device refuses an unsafe command itself (tank emptied after the cloud-side check)
        sim.device.inject(tank_level=3.0)
        from app.db.session import SessionLocal
        from app.models import Device
        from app.services import command_service

        with SessionLocal() as db:
            row = db.get(Device, __import__("uuid").UUID(device["id"]))
            direct = command_service.issue_command(db, row, "pump_on", params={"duration_s": 30, "max_litres": 5})
            direct_id = str(direct.id)
        rejected = wait_for(lambda: client.get(f"{API}/irrigation/commands/{direct_id}", headers=headers).json()
                            if client.get(f"{API}/irrigation/commands/{direct_id}",
                                          headers=headers).json()["status"] == "rejected" else None)
        assert rejected and rejected["reason"] == "tank_low" and sim.device.pump is False
    finally:
        sim.stop()


def test_broker_rejects_unauthenticated_and_unencrypted_clients(stack):
    broker = stack["broker"]
    device = add_device(stack, "auth")
    ca = str(broker.ca)
    assert try_connect(broker.port, username=device["uid"], password=device["secret"], ca=ca)[0] is True
    assert try_connect(broker.port, username=device["uid"], password="wrong-password-123", ca=ca)[0] is False
    assert try_connect(broker.port, username="esp32-notregistered", password=device["secret"], ca=ca)[0] is False
    assert try_connect(broker.port, ca=ca)[0] is False                                   # anonymous
    assert try_connect(broker.port, username=device["uid"], password=device["secret"], tls=False)[0] is False
    ok, reason = try_connect(broker.port, username=device["uid"], password=device["secret"], ca=None)
    assert ok is False and "SSL" in reason  # broker certificate is not trusted without the project CA

    # deleting the device removes its broker credentials
    stack["client"].delete(f"{API}/devices/{device['id']}", headers=stack["headers"])
    broker.reload()
    assert try_connect(broker.port, username=device["uid"], password=device["secret"], ca=ca)[0] is False


def test_topic_acl_isolates_devices(stack):
    broker = stack["broker"]
    victim = add_device(stack, "victim")
    attacker = add_device(stack, "attacker")
    client, headers = stack["client"], stack["headers"]

    received = []
    spy = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=attacker["uid"])
    spy.username_pw_set(attacker["uid"], attacker["secret"])
    spy.tls_set_context(ssl.create_default_context(cafile=str(broker.ca)))
    payloads = []
    spy.on_message = lambda c, u, m: (received.append(m.topic), payloads.append(m.payload.decode()))
    ready = threading.Event()
    spy.on_connect = lambda c, u, f, rc, p=None: (c.subscribe("smartirrigation/#", qos=1), ready.set())
    spy.connect("localhost", broker.port)
    spy.loop_start()
    assert ready.wait(5)
    time.sleep(0.3)
    try:
        # 1. the attacker publishes telemetry in the victim's name: dropped by the broker ACL
        forged = {"device_id": victim["uid"], "ts": int(time.time()), "seq": 1, "soil_moisture": 99.0}
        spy.publish(f"smartirrigation/{victim['uid']}/telemetry", json.dumps(forged), qos=1)
        # ... while telemetry on its own topic is accepted
        own = {"device_id": attacker["uid"], "ts": int(time.time()), "seq": 1, "soil_moisture": 12.0}
        spy.publish(f"smartirrigation/{attacker['uid']}/telemetry", json.dumps(own), qos=1)

        def latest(zone_id):
            rows = client.get(f"{API}/sensors/latest?zone_id={zone_id}", headers=headers).json()
            return rows[0]["reading"] if rows else None

        assert wait_for(lambda: latest(attacker["zone"]["id"]))["soil_moisture_pct"] == 12.0
        time.sleep(0.5)
        assert latest(victim["zone"]["id"]) is None, "forged telemetry must not be stored"

        # 2. commands for the victim are not visible to the attacker (who subscribed to everything)
        victim_sim = connect_sim(stack, victim)
        try:
            assert wait_for(lambda: api_device(stack, victim)["status"] == "online")
            before = len(victim_sim.device._seen)
            response = client.post(f"{API}/irrigation/zones/{victim['zone']['id']}/emergency-stop", headers=headers)
            assert response.status_code == 202
            victim_sim.device.tick()
            assert wait_for(lambda: (victim_sim.device.tick() or True) and victim_sim.device.estop, 5)
            assert len(victim_sim.device._seen) > before
        finally:
            victim_sim.stop()
        time.sleep(0.3)
        foreign = [t for t in received if f"/{attacker['uid']}/" not in t]
        assert foreign == [], f"attacker received other devices' messages: {foreign}"

        # 3. a device cannot inject commands, not even to itself
        #    (its own command topic legitimately delivers the backend's set_config, so look at the body)
        spy.publish(f"smartirrigation/{attacker['uid']}/commands",
                    json.dumps({"command_id": "injected-by-device", "type": "pump_on"}), qos=1)
        time.sleep(0.5)
        assert not any("injected-by-device" in body for body in payloads)
        assert any('"set_config"' in body for body in payloads)  # the legitimate backend command did arrive
    finally:
        spy.loop_stop()
        spy.disconnect()


def test_last_will_marks_a_crashed_device_offline(stack):
    device = add_device(stack, "lastwill")
    sim = connect_sim(stack, device)
    sim.device.tick()
    assert wait_for(lambda: api_device(stack, device)["status"] == "online")
    sim.stop(graceful=False)  # power cut: the socket closes without an MQTT DISCONNECT
    assert wait_for(lambda: api_device(stack, device)["status"] == "offline", 15), "Last-Will was not processed"
    alerts = stack["client"].get(f"{API}/devices/{device['id']}/alerts", headers=stack["headers"]).json()
    assert any(a["type"] == "device_offline" for a in alerts)


def test_system_status_reports_the_live_broker_connection(stack):
    status = stack["client"].get(f"{API}/system/status").json()
    assert status["mqtt"] == {"enabled": True, "connected": True, "tls": True, "messages": status["mqtt"]["messages"]}
    assert status["mqtt"]["messages"]["accepted"] > 0 and status["simulator_enabled"] is False
