"""MQTT topic layout.

    smartirrigation/{device_id}/telemetry   device -> cloud
    smartirrigation/{device_id}/status      device -> cloud   retained, Last-Will = offline (QoS 1)
    smartirrigation/{device_id}/commands    cloud  -> device  QoS 1
    smartirrigation/{device_id}/ack         device -> cloud
    smartirrigation/{device_id}/alerts      device -> cloud

Quality of service: the backend subscribes and publishes commands with QoS 1, and the
ESP32 subscribes to its command topic with QoS 1. The ESP32 firmware uses PubSubClient,
which can only *publish* with QoS 0, so device -> cloud delivery is protected at the
application level instead: acknowledgements and alerts wait in an outbox and are re-sent
until the publish succeeds, telemetry taken while offline is buffered and replayed, and
every command is tracked by its unique ``command_id`` until an ack arrives or it expires.
(The Python device simulator in tests/simulator publishes with QoS 1.)
"""
from __future__ import annotations

import re
from typing import Optional, Tuple

from app.config.settings import get_settings

TELEMETRY = "telemetry"
STATUS = "status"
COMMANDS = "commands"
ACK = "ack"
ALERTS = "alerts"
INBOUND_KINDS = (TELEMETRY, STATUS, ACK, ALERTS)

DEVICE_UID_RE = re.compile(r"^[A-Za-z0-9_-]{3,40}$")


def root() -> str:
    return get_settings().mqtt_topic_root.strip("/")


def topic_for(device_uid: str, kind: str) -> str:
    return f"{root()}/{device_uid}/{kind}"


def subscriptions() -> list[str]:
    return [f"{root()}/+/{kind}" for kind in INBOUND_KINDS]


def parse_topic(topic: str) -> Optional[Tuple[str, str]]:
    """Return (device_uid, kind) or None when the topic is not one of ours."""
    parts = topic.split("/")
    if len(parts) != 3 or parts[0] != root():
        return None
    device_uid, kind = parts[1], parts[2]
    if not DEVICE_UID_RE.match(device_uid) or kind not in (*INBOUND_KINDS, COMMANDS):
        return None
    return device_uid, kind
