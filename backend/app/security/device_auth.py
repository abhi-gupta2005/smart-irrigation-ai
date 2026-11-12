"""Device-level credentials.

Every ESP32 gets its own identifier (``device_uid`` = MQTT username = topic segment)
and a random 256-bit secret (MQTT password). The backend stores only a SHA-256 hash.
The broker enforces the credential and an ACL that restricts each device to
``smartirrigation/<its own uid>/#`` (see mqtt/config/acl.conf).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
import threading
from pathlib import Path

_passwd_lock = threading.Lock()


def generate_device_uid() -> str:
    return f"esp32-{secrets.token_hex(4)}"


def generate_device_secret() -> str:
    return secrets.token_urlsafe(32)


def hash_device_secret(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def verify_device_secret(secret: str, secret_hash: str) -> bool:
    return hmac.compare_digest(hash_device_secret(secret), secret_hash)


def mosquitto_password_hash(password: str, iterations: int = 101) -> str:
    """Mosquitto 2.x password-file hash: ``$7$<iter>$<salt b64>$<PBKDF2-HMAC-SHA512 b64>``."""
    salt = os.urandom(12)
    digest = hashlib.pbkdf2_hmac("sha512", password.encode("utf-8"), salt, iterations, dklen=64)
    return f"$7${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def upsert_mosquitto_user(passwd_file: str | os.PathLike, username: str, password: str | None) -> None:
    """Add / replace (or remove when ``password`` is None) a user in a Mosquitto password file.

    Mosquitto re-reads the file on SIGHUP (``docker compose kill -s HUP mosquitto``).
    """
    path = Path(passwd_file)
    with _passwd_lock:
        lines = path.read_text().splitlines() if path.exists() else []
        lines = [ln for ln in lines if ln.strip() and not ln.startswith(f"{username}:")]
        if password is not None:
            lines.append(f"{username}:{mosquitto_password_hash(password)}")
        content = "\n".join(lines) + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            # Rewrite in place: keeps the owner and mode the administrator gave the file, which the
            # broker (usually a different OS user / container) needs in order to read it.
            with path.open("r+", encoding="utf-8") as handle:
                handle.seek(0)
                handle.write(content)
                handle.truncate()
        else:
            path.write_text(content, encoding="utf-8")
            try:
                os.chmod(path, 0o640)
            except OSError:  # pragma: no cover - e.g. Windows bind mounts
                pass
