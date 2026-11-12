#!/usr/bin/env python3
"""SIMULATED ESP32 over a real MQTT broker (MOCK DEVICE – clearly flagged "sim": true).

Connects to the broker exactly like the firmware does (TLS, per-device credentials, Last-Will,
command subscription) and behaves like a controller with sensors, pump and local safety rules.
Use it to test the broker set-up and the whole cloud path before the hardware is built.

    python tests/simulator/esp32_simulator.py --device-id esp32-3fa9c1d2 --secret <device secret> \
        --host localhost --port 8883 --ca mqtt/certs/ca.crt --zone-id <zone uuid> --farm-id <farm uuid>

Register the device in the web application first (Devices -> Register device) and add it to the
broker's password file (mqtt/scripts/manage_devices.py). Stop with Ctrl+C.
"""
from __future__ import annotations

import argparse
import json
import ssl
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))

import paho.mqtt.client as mqtt  # noqa: E402

from app.simulator.device import SimulatedDevice  # noqa: E402


class MqttSimulatedDevice:
    """SimulatedDevice + a paho-mqtt connection that mirrors the firmware's MQTT behaviour."""

    def __init__(self, device_id: str, secret: str, host: str, port: int, *, ca_cert: str | None = None,
                 tls: bool = True, topic_root: str = "smartirrigation", interval_s: float = 5.0, **device_kwargs):
        self.device_id = device_id
        self.root = topic_root
        self.interval_s = interval_s
        self.host, self.port = host, port
        self.connected = threading.Event()
        self.connect_error: str | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.device = SimulatedDevice(device_id, self._publish, **device_kwargs)

        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=device_id, clean_session=True)
        self.client.username_pw_set(device_id, secret)
        if tls:
            context = ssl.create_default_context(cafile=ca_cert)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            self.client.tls_set_context(context)
        # Last-Will: the broker publishes this if the device disappears without saying goodbye.
        self.client.will_set(self._topic("status"), json.dumps({"device_id": device_id, "state": "offline"}),
                             qos=1, retain=True)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def _topic(self, kind: str) -> str:
        return f"{self.root}/{self.device_id}/{kind}"

    def _publish(self, kind: str, payload: dict) -> None:
        self.client.publish(self._topic(kind), json.dumps(payload), qos=1, retain=(kind == "status"))

    def _on_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code.is_failure:
            self.connect_error = str(reason_code)
            return
        client.subscribe(self._topic("commands"), qos=1)
        self.connected.set()
        self.device.publish_status()

    def _on_disconnect(self, client, userdata, flags, reason_code, properties=None):
        self.connected.clear()

    def _on_message(self, client, userdata, message):
        try:
            self.device.enqueue_command(json.loads(message.payload))
        except ValueError:
            pass  # malformed command: ignored, like the firmware does

    def start(self, wait_s: float = 10.0) -> bool:
        self.client.connect_async(self.host, self.port, keepalive=30)
        self.client.loop_start()
        return self.connected.wait(wait_s)

    def run_forever(self) -> None:
        while not self._stop.wait(self.interval_s):
            if self.connected.is_set():
                self.device.tick()

    def start_ticking(self) -> None:
        self._thread = threading.Thread(target=self.run_forever, name=f"sim-{self.device_id}", daemon=True)
        self._thread.start()

    def stop(self, graceful: bool = True) -> None:
        self._stop.set()
        if graceful:
            self.client.disconnect()
            self.client.loop_stop()
        else:  # simulate a crash / power cut: drop the socket without a DISCONNECT -> Last-Will fires
            sock = self.client.socket()
            self.client.loop_stop()
            if sock is not None:
                sock.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--device-id", required=True)
    parser.add_argument("--secret", required=True)
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8883)
    parser.add_argument("--ca", default=str(ROOT / "mqtt" / "certs" / "ca.crt"))
    parser.add_argument("--no-tls", action="store_true", help="plain TCP (only for a local test broker)")
    parser.add_argument("--farm-id", default=None)
    parser.add_argument("--zone-id", default=None)
    parser.add_argument("--area-m2", type=float, default=50.0)
    parser.add_argument("--soil-type", default="loam")
    parser.add_argument("--flow-lpm", type=float, default=8.0)
    parser.add_argument("--interval", type=float, default=5.0, help="seconds between telemetry messages")
    parser.add_argument("--time-scale", type=float, default=60.0, help="soil-physics speed-up factor")
    args = parser.parse_args()

    sim = MqttSimulatedDevice(
        args.device_id, args.secret, args.host, args.port, ca_cert=None if args.no_tls else args.ca,
        tls=not args.no_tls, interval_s=args.interval, farm_id=args.farm_id, zone_id=args.zone_id,
        area_m2=args.area_m2, soil_type=args.soil_type, flow_lpm=args.flow_lpm, time_scale=args.time_scale)
    print(f"SIMULATED device {args.device_id} connecting to {args.host}:{args.port} (tls={not args.no_tls}) ...")
    if not sim.start():
        print(f"Could not connect: {sim.connect_error or 'timeout'}. Check the host, the CA certificate and that "
              "the device is in the broker's password file.", file=sys.stderr)
        sim.stop()
        return 1
    print("Connected. Publishing simulated telemetry; waiting for commands. Ctrl+C to stop.")
    try:
        sim.run_forever()
    except KeyboardInterrupt:
        print("\nStopping.")
    sim.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
