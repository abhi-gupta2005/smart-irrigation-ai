"""Password hashing (bcrypt) and password policy."""
from __future__ import annotations

import base64
import hashlib

import bcrypt

MIN_PASSWORD_LENGTH = 8


def _prepare(password: str) -> bytes:
    # bcrypt only reads the first 72 bytes; pre-hash so long passphrases keep their full entropy.
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prepare(password), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(_prepare(password), password_hash.encode("ascii"))
    except ValueError:
        return False


def validate_password_strength(password: str) -> None:
    """Raise ValueError when the password does not meet the minimum policy."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long")
    if password.isdigit() or password.isalpha():
        raise ValueError("Password must contain both letters and digits or symbols")
