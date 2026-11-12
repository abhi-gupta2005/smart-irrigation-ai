"""Cross-language contract test: the real firmware payload code (C++) against the real backend
validation schemas (Python), in both directions."""
from __future__ import annotations

import json
import shutil
import subprocess
import uuid

import pytest
from conftest import ROOT, TMP

HOST_DIR = ROOT / "tests" / "firmware_host"
FW = ROOT / "firmware" / "src"
PURE = [FW / "core" / "JsonCodec.cpp", FW / "sensors" / "Calibration.cpp", FW / "communication" / "Payloads.cpp",
        FW / "safety" / "SafetyRules.cpp"]


@pytest.fixture(scope="module")
def tool():
    if not shutil.which("g++"):
        pytest.skip("g++ not installed")
    binary = TMP / "contract_tool"
    subprocess.run(["g++", "-std=c++17", "-O1", str(HOST_DIR / "contract_tool.cpp"), *map(str, PURE), "-o",
                    str(binary)], check=True, capture_output=True)
    return binary


def test_every_firmware_payload_passes_backend_validation(tool):
    from app.mqtt.payloads import AckPayload, AlertPayload, StatusPayload, TelemetryPayload

    schemas = {"telemetry": TelemetryPayload, "status": StatusPayload, "ack": AckPayload, "alerts": AlertPayload}
    lines = subprocess.run([str(tool), "emit"], check=True, capture_output=True, text=True).stdout.splitlines()
    parsed = {}
    for line in lines:
        kind, raw = line.split("\t", 1)
        document = json.loads(raw)  # must be valid JSON
        parsed.setdefault(kind, []).append(schemas[kind].model_validate(document))
    assert {k: len(v) for k, v in parsed.items()} == {"telemetry": 2, "status": 2, "ack": 3, "alerts": 2}

    live, faulty = parsed["telemetry"]
    assert live.soil_moisture == 37.4 and live.temperature == 29.1 and live.tank_level == 72.0
    assert live.invalid_fields == [] and live.sim is False and live.buffered is False
    assert faulty.buffered is True and faulty.soil_moisture is None and faulty.rain is None  # faults -> null
    online, offline = parsed["status"]
    assert online.state == "online" and online.sensors["dht"] == "fault" and online.mode == "offline_failsafe"
    assert online.estop is True and offline.state == "offline"
    accepted, completed, rejected = parsed["ack"]
    assert accepted.status == "accepted" and completed.litres == 15.87 and completed.reason == "duration"
    assert rejected.status == "rejected" and rejected.reason == "tank_low"
    assert parsed["alerts"][1].code == "LOCAL_IRRIGATION_END" and parsed["alerts"][1].duration_s == 120


def test_firmware_reasons_are_known_to_the_backend():
    """Stop / reject reasons are plain strings on the wire; both sides must use the same words."""
    from app.services.ingestion_service import ALERT_CODE_MAP, SAFETY_STOP_REASONS

    source = (FW / "safety" / "SafetyRules.cpp").read_text()
    for reason in ("estop", "tank_low", "dry_run"):
        assert f'"{reason}"' in source and reason in SAFETY_STOP_REASONS
    monitor = (FW / "safety" / "SafetyMonitor.cpp").read_text()
    for code in ("ESTOP", "DRY_RUN", "TANK_LOW", "LEAK", "LOCAL_IRRIGATION_START", "LOCAL_IRRIGATION_END"):
        assert f'"{code}"' in monitor and code in ALERT_CODE_MAP


def test_backend_commands_are_understood_by_the_firmware_parser(tool):
    from app.mqtt.payloads import CommandPayload

    def parse(wire: dict) -> dict:
        out = subprocess.run([str(tool), "parse"], input=json.dumps(wire), check=True, capture_output=True, text=True)
        return json.loads(out.stdout)

    command_id = uuid.uuid4()
    pump = parse(CommandPayload(command_id=command_id, type="pump_on", zone_id=str(uuid.uuid4()), valve=1,
                                duration_s=375, max_litres=40.0, issued_at=1794400000,
                                expires_at=1794400120).to_wire())
    assert pump["ok"] and pump["command_id"] == str(command_id) and pump["type"] == "pump_on"
    assert pump["duration_s"] == 375 and pump["max_litres"] == 40.0 and pump["valve"] == 1
    assert pump["issued_at"] == 1794400000 and pump["expires_at"] == 1794400120 and pump["has_config"] is False

    from app.models import Zone
    from app.services.command_service import device_config_for_zone

    zone = Zone(max_duration_s=600, max_litres_per_event=60.0, min_tank_level_pct=20.0, moisture_min_pct=28.5,
                moisture_target_pct=54.0, min_interval_minutes=90)
    config = parse(CommandPayload(command_id=uuid.uuid4(), type="set_config", config=device_config_for_zone(zone),
                                  issued_at=1, expires_at=2).to_wire())
    assert config["ok"] and config["type"] == "set_config" and config["has_config"] is True
    assert config["config_mask"] == 0b111111  # every field the backend sends is recognised
    assert config["cfg_max_duration_s"] == 600 and config["cfg_max_litres"] == 60.0
    assert config["cfg_min_tank_pct"] == 20.0 and config["cfg_moisture_min_pct"] == 28.5
    assert config["cfg_moisture_target_pct"] == 54.0 and config["cfg_min_interval_min"] == 90

    from app.models.enums import COMMAND_TYPES

    for name in COMMAND_TYPES:  # every command type the backend can issue maps to a firmware handler
        result = parse(CommandPayload(command_id=uuid.uuid4(), type=name, issued_at=1, expires_at=2).to_wire())
        assert result["ok"] and result["type"] == name, name
    assert parse({"type": "pump_on"}) == {"ok": False}
