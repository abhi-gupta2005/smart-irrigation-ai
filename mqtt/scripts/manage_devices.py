#!/usr/bin/env python3
"""Manage the Mosquitto password file (mqtt/config/passwd).

    python mqtt/scripts/manage_devices.py add backend                 # backend service account (prompts)
    python mqtt/scripts/manage_devices.py add esp32-3fa9c1d2          # a device (paste its secret)
    python mqtt/scripts/manage_devices.py add esp32-3fa9c1d2 --password <secret>
    python mqtt/scripts/manage_devices.py remove esp32-3fa9c1d2
    python mqtt/scripts/manage_devices.py list

After a change Mosquitto must re-read the file:
    docker compose -f deployment/docker-compose.yml kill -s HUP mosquitto      (or restart the service)

Writes the same PBKDF2-SHA512 format as `mosquitto_passwd` (verified against Mosquitto 2.0), so no
Mosquitto tools are needed on the machine. The backend can also maintain this file automatically
when MQTT_PASSWD_FILE points to it.
"""
from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import os
import re
import sys
from pathlib import Path

DEFAULT_FILE = Path(__file__).resolve().parents[1] / "config" / "passwd"
NAME_RE = re.compile(r"^[A-Za-z0-9_-]{3,40}$")


def password_hash(password: str, iterations: int = 101) -> str:
    salt = os.urandom(12)
    digest = hashlib.pbkdf2_hmac("sha512", password.encode("utf-8"), salt, iterations, dklen=64)
    return f"$7${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def read(path: Path) -> dict:
    if not path.exists():
        return {}
    entries = {}
    for line in path.read_text().splitlines():
        if ":" in line:
            name, value = line.split(":", 1)
            entries[name] = value
    return entries


def write(path: Path, entries: dict) -> None:
    content = "".join(f"{name}:{value}\n" for name, value in sorted(entries.items()))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():  # keep the owner / mode chosen by the administrator (the broker must be able to read it)
        with path.open("r+", encoding="utf-8") as handle:
            handle.write(content)
            handle.truncate()
        return
    path.write_text(content, encoding="utf-8")
    try:
        os.chmod(path, 0o640)
    except OSError:
        pass
    print(f"created {path} (mode 640). Make sure the user running Mosquitto can read it.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Manage Mosquitto users for the Smart Irrigation platform")
    parser.add_argument("action", choices=["add", "remove", "list"])
    parser.add_argument("username", nargs="?")
    parser.add_argument("--password", help="omit to be prompted (recommended)")
    parser.add_argument("--file", type=Path, default=DEFAULT_FILE)
    args = parser.parse_args()
    entries = read(args.file)

    if args.action == "list":
        for name in sorted(entries):
            print(name)
        print(f"{len(entries)} user(s) in {args.file}")
        return 0
    if not args.username or not NAME_RE.match(args.username):
        print("A username of 3-40 characters (letters, digits, '-' or '_') is required.", file=sys.stderr)
        return 2
    if args.action == "remove":
        if entries.pop(args.username, None) is None:
            print(f"{args.username} is not in {args.file}", file=sys.stderr)
            return 1
        write(args.file, entries)
        print(f"removed {args.username}")
        return 0
    password = args.password or getpass.getpass(f"Password / device secret for {args.username}: ")
    if len(password) < 12:
        print("Refusing a password shorter than 12 characters.", file=sys.stderr)
        return 2
    existed = args.username in entries
    entries[args.username] = password_hash(password)
    write(args.file, entries)
    print(f"{'updated' if existed else 'added'} {args.username} in {args.file}")
    print("Reload the broker (SIGHUP or restart) to apply the change.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
