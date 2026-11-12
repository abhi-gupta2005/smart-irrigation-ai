"""Inbound MQTT message dispatch: parse -> validate -> hand over to the ingestion service."""
from __future__ import annotations

import json
import logging
from typing import Union

from pydantic import ValidationError

from app.db.session import session_scope

from . import topics
from .payloads import AckPayload, AlertPayload, StatusPayload, TelemetryPayload

log = logging.getLogger(__name__)

MAX_PAYLOAD_BYTES = 4096

_SCHEMAS = {
    topics.TELEMETRY: TelemetryPayload,
    topics.STATUS: StatusPayload,
    topics.ACK: AckPayload,
    topics.ALERTS: AlertPayload,
}

# Counters exposed through /api/v1/system/status for troubleshooting.
stats = {"received": 0, "accepted": 0, "rejected": 0}


def dispatch_message(topic: str, raw: Union[bytes, str]) -> bool:
    """Process one inbound message. Returns True when it was accepted and stored."""
    from app.services import ingestion_service  # local import: avoids an import cycle

    stats["received"] += 1
    parsed = topics.parse_topic(topic)
    if parsed is None or parsed[1] not in _SCHEMAS:
        log.warning("Ignoring message on unexpected topic %r", topic)
        stats["rejected"] += 1
        return False
    device_uid, kind = parsed
    if len(raw) > MAX_PAYLOAD_BYTES:
        log.warning("Dropping oversized %s payload from %s (%d bytes)", kind, device_uid, len(raw))
        stats["rejected"] += 1
        return False
    try:
        data = json.loads(raw)
        payload = _SCHEMAS[kind].model_validate(data)
    except (ValueError, ValidationError) as exc:
        log.warning("Invalid %s payload from %s: %s", kind, device_uid, str(exc).replace("\n", " ")[:300])
        stats["rejected"] += 1
        return False
    if payload.device_id != device_uid:
        # A device may only speak for itself (the broker ACL enforces the topic, this the body).
        log.warning("Device id mismatch: topic=%s payload=%s", device_uid, payload.device_id)
        stats["rejected"] += 1
        return False
    try:
        with session_scope() as db:
            handler = getattr(ingestion_service, f"handle_{kind}")
            accepted = handler(db, device_uid, payload)
    except Exception:
        log.exception("Failed to process %s message from %s", kind, device_uid)
        stats["rejected"] += 1
        return False
    stats["accepted" if accepted else "rejected"] += 1
    return bool(accepted)
