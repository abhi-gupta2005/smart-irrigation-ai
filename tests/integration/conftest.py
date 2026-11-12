"""Integration tests against a REAL Mosquitto broker (TLS, password file, ACL) and, optionally,
the firmware contract tool. Run them from the repository root in their own process:

    python -m pytest tests/integration

Requirements: `mosquitto` and `openssl` on PATH (the broker tests are skipped otherwise) and g++
for the firmware contract test. The broker is started on a free local port with a temporary
configuration; nothing outside the temporary directory is touched.
"""
from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TMP = Path(tempfile.mkdtemp(prefix="smartirrigation-integration-"))
BACKEND_PASSWORD = "integration-backend-password"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


PORT = _free_port()
os.environ.update({
    "ENVIRONMENT": "test",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(TMP / 'integration.db').as_posix()}",
    "JWT_SECRET": "integration-secret-0123456789abcdef0123456789abcdef",
    "AUTH_PROVIDER": "local", "STORAGE_PROVIDER": "local", "LOCAL_STORAGE_DIR": str(TMP / "storage"),
    "MQTT_ENABLED": "true", "MQTT_HOST": "localhost", "MQTT_PORT": str(PORT), "MQTT_TLS": "true",
    "MQTT_CA_CERT": str(TMP / "certs" / "ca.crt"), "MQTT_USERNAME": "backend", "MQTT_PASSWORD": BACKEND_PASSWORD,
    "MQTT_PASSWD_FILE": str(TMP / "config" / "passwd"), "MQTT_CLIENT_ID": "integration-backend",
    "SIMULATOR_ENABLED": "false", "WORKERS_ENABLED": "false", "SMTP_HOST": "",
    "RATE_LIMIT_PER_MINUTE": "100000", "AUTH_RATE_LIMIT_PER_MINUTE": "100000",
    "WEATHER_BASE_URL": "https://weather.invalid/v1/forecast", "WEATHER_TIMEOUT_S": "1",
})
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT))


class Broker:
    def __init__(self) -> None:
        self.port = PORT
        self.ca = TMP / "certs" / "ca.crt"
        self.passwd = TMP / "config" / "passwd"
        self.process: subprocess.Popen | None = None
        self.log = TMP / "mosquitto.log"

    def setup(self) -> None:
        (TMP / "config").mkdir(parents=True, exist_ok=True)
        (TMP / "data").mkdir(exist_ok=True)
        # Certificates with the project's own script (so the script itself is tested too).
        script = ROOT / "mqtt" / "scripts" / "generate_certs.sh"
        work = TMP / "mqtt"
        (work / "scripts").mkdir(parents=True, exist_ok=True)
        shutil.copy(script, work / "scripts" / "generate_certs.sh")
        subprocess.run(["bash", str(work / "scripts" / "generate_certs.sh"), "localhost", "127.0.0.1"],
                       check=True, capture_output=True)
        shutil.copytree(work / "certs", TMP / "certs", dirs_exist_ok=True)
        # Password file written by the project's own tool (PBKDF2 format) and the shipped ACL.
        subprocess.run([sys.executable, str(ROOT / "mqtt" / "scripts" / "manage_devices.py"), "add", "backend",
                        "--password", BACKEND_PASSWORD, "--file", str(self.passwd)], check=True,
                       capture_output=True)
        shutil.copy(ROOT / "mqtt" / "config" / "acl.conf", TMP / "config" / "acl.conf")
        # The shipped mosquitto.conf with only the container paths and the port replaced.
        conf = (ROOT / "mqtt" / "config" / "mosquitto.conf").read_text()
        conf = conf.replace("/mosquitto/config/", f"{TMP}/config/").replace("/mosquitto/certs/", f"{TMP}/certs/")
        conf = conf.replace("/mosquitto/data/", f"{TMP}/data/").replace("listener 8883", f"listener {self.port} 127.0.0.1")
        (TMP / "config" / "mosquitto.conf").write_text(conf)
        for path in list((TMP / "config").iterdir()) + list((TMP / "certs").iterdir()):
            path.chmod(0o644)
        for path in (TMP, TMP / "config", TMP / "certs", TMP / "data"):
            path.chmod(0o777)

    def start(self) -> None:
        self.process = subprocess.Popen(["mosquitto", "-c", str(TMP / "config" / "mosquitto.conf")],
                                        stdout=self.log.open("w"), stderr=subprocess.STDOUT)
        deadline = time.time() + 10
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError(f"mosquitto exited: {self.log.read_text()}")
            with socket.socket() as s:
                if s.connect_ex(("127.0.0.1", self.port)) == 0:
                    return
            time.sleep(0.1)
        raise RuntimeError("mosquitto did not start listening")

    def reload(self) -> None:
        """Re-read the password file (what `kill -s HUP` does in production)."""
        self.process.send_signal(1)
        time.sleep(0.4)

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=5)


@pytest.fixture(scope="session")
def broker():
    if not shutil.which("mosquitto") or not shutil.which("openssl"):
        pytest.skip("mosquitto / openssl not installed")
    b = Broker()
    b.setup()
    b.start()
    yield b
    b.stop()


def wait_for(predicate, timeout: float = 10.0, interval: float = 0.1):
    """Poll until predicate() is truthy; returns its value (or the last falsy value on timeout)."""
    deadline = time.time() + timeout
    value = predicate()
    while not value and time.time() < deadline:
        time.sleep(interval)
        value = predicate()
    return value
