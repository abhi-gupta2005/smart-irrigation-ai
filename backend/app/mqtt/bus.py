"""Message transport between the backend and devices.

``MessageRouter`` hides two transports behind one ``publish`` call:
* ``PahoTransport``      – a real MQTT broker (TLS + per-client credentials).
* ``InProcessTransport`` – loop-back used by the built-in device simulator and the tests.
  It carries exactly the same topics and JSON payloads as the broker would.

Inbound messages from either transport go through ``app.mqtt.handlers.dispatch_message``.
"""
from __future__ import annotations

import json
import logging
import ssl
import threading
from typing import Callable, Dict, Optional

from app.config.settings import get_settings

from . import topics

log = logging.getLogger(__name__)

InboundHandler = Callable[[str, bytes], None]
CommandCallback = Callable[[dict], None]


class InProcessTransport:
    """Loop-back transport for simulated devices running inside the backend process."""

    def __init__(self, inbound: InboundHandler) -> None:
        self._inbound = inbound
        self._devices: Dict[str, CommandCallback] = {}
        self._lock = threading.Lock()

    def attach_device(self, device_uid: str, on_command: CommandCallback) -> None:
        with self._lock:
            self._devices[device_uid] = on_command

    def detach_device(self, device_uid: str) -> None:
        with self._lock:
            self._devices.pop(device_uid, None)

    def has_device(self, device_uid: str) -> bool:
        with self._lock:
            return device_uid in self._devices

    def deliver_command(self, device_uid: str, payload: dict) -> bool:
        with self._lock:
            callback = self._devices.get(device_uid)
        if callback is None:
            return False
        callback(json.loads(json.dumps(payload)))  # same serialisation boundary as the broker
        return True

    def publish_from_device(self, device_uid: str, kind: str, payload: dict) -> None:
        self._inbound(topics.topic_for(device_uid, kind), json.dumps(payload).encode("utf-8"))


class PahoTransport:
    """MQTT client for a real broker (Mosquitto, EMQX, HiveMQ, ...)."""

    def __init__(self, inbound: InboundHandler) -> None:
        import paho.mqtt.client as mqtt

        settings = get_settings()
        self._inbound = inbound
        self._connected = threading.Event()
        self._client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=settings.mqtt_client_id, clean_session=False
        )
        if settings.mqtt_username:
            self._client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
        if settings.mqtt_tls:
            context = ssl.create_default_context(cafile=settings.mqtt_ca_cert or None)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            self._client.tls_set_context(context)
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    # paho callbacks ------------------------------------------------------
    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            log.error("MQTT connection refused: %s", reason_code)
            return
        self._connected.set()
        for topic in topics.subscriptions():
            client.subscribe(topic, qos=1)
        log.info("MQTT connected, subscribed to %s", ", ".join(topics.subscriptions()))

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self._connected.clear()
        log.warning("MQTT disconnected: %s (automatic reconnect active)", reason_code)

    def _on_message(self, client, userdata, message):
        try:
            self._inbound(message.topic, message.payload)
        except Exception:  # never let a handler error kill the network thread
            log.exception("Unhandled error while processing MQTT message on %s", message.topic)

    # API -------------------------------------------------------------------
    def start(self) -> None:
        settings = get_settings()
        log.info("Connecting to MQTT broker %s:%s (tls=%s)", settings.mqtt_host, settings.mqtt_port,
                 settings.mqtt_tls)
        self._client.connect_async(settings.mqtt_host, settings.mqtt_port, keepalive=30)
        self._client.loop_start()

    def stop(self) -> None:
        self._client.loop_stop()
        try:
            self._client.disconnect()
        except Exception:  # pragma: no cover
            pass
        self._connected.clear()

    @property
    def connected(self) -> bool:
        return self._connected.is_set()

    def wait_connected(self, timeout: float = 10.0) -> bool:
        return self._connected.wait(timeout)

    def publish(self, topic: str, payload: dict, qos: int = 1, retain: bool = False) -> bool:
        if not self.connected:
            return False
        info = self._client.publish(topic, json.dumps(payload), qos=qos, retain=retain)
        return info.rc == 0


class MessageRouter:
    def __init__(self) -> None:
        from .handlers import dispatch_message

        self.local = InProcessTransport(dispatch_message)
        self.mqtt: Optional[PahoTransport] = None
        self._dispatch = dispatch_message

    def start(self) -> None:
        if get_settings().mqtt_enabled and self.mqtt is None:
            self.mqtt = PahoTransport(self._dispatch)
            self.mqtt.start()

    def stop(self) -> None:
        if self.mqtt is not None:
            self.mqtt.stop()
            self.mqtt = None

    @property
    def mqtt_connected(self) -> bool:
        return self.mqtt is not None and self.mqtt.connected

    def can_reach(self, device_uid: str) -> bool:
        return self.local.has_device(device_uid) or self.mqtt_connected

    def publish_command(self, device_uid: str, payload: dict) -> bool:
        """Publish a command to a device. Returns False when no transport can carry it."""
        if self.local.has_device(device_uid):
            return self.local.deliver_command(device_uid, payload)
        if self.mqtt is not None:
            return self.mqtt.publish(topics.topic_for(device_uid, topics.COMMANDS), payload, qos=1)
        return False


_router: Optional[MessageRouter] = None


def get_bus() -> MessageRouter:
    global _router
    if _router is None:
        _router = MessageRouter()
    return _router


def reset_bus() -> None:
    """Drop the router (tests)."""
    global _router
    if _router is not None:
        _router.stop()
    _router = None
