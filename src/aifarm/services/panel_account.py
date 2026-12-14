"""Panel sign-in password and display name. The API token stays separate."""

from __future__ import annotations

import hashlib
import hmac
import secrets

ITERATIONS = 200_000


def hash_password(password: str) -> dict:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return {"salt": salt.hex(), "hash": digest.hex(), "iterations": ITERATIONS}


def password_configured(stored: object) -> bool:
    return isinstance(stored, dict) and bool(stored.get("hash")) and bool(stored.get("salt"))


def password_matches(password: str, stored: object) -> bool:
    if not isinstance(stored, dict):
        return False
    try:
        salt = bytes.fromhex(str(stored.get("salt") or ""))
        expected = bytes.fromhex(str(stored.get("hash") or ""))
        rounds = int(stored.get("iterations") or ITERATIONS)
    except (TypeError, ValueError):
        return False
    if not salt or not expected or rounds < 1:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return hmac.compare_digest(digest, expected)
