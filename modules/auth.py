"""Local user accounts with roles (production hardening; enable with AUTH_REQUIRED=true).

Passwords are hashed with scrypt from the Python standard library (no custom cryptography) with a random salt.
Accounts lock for 5 minutes after 5 failed attempts. Roles:
  viewer   - requirements, matrix, knowledge (public), evaluation
  reviewer - viewer + confidential evidence (authorized mode) + review decisions
  admin    - reviewer + Document security (register / process / delete)
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
from datetime import datetime, timedelta, timezone

from database import db_manager as db
from database.models import UserRow

ROLES = ("viewer", "reviewer", "admin")
MAX_FAILURES, LOCK_MINUTES, MIN_PASSWORD = 5, 5, 10
_USER_RE = re.compile(r"^[A-Za-z0-9_.-]{3,40}$")
_N, _R, _P = 2 ** 14, 8, 1


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or os.urandom(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, dk = stored.split("$")
        calc = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calc.hex(), dk)
    except (ValueError, TypeError):
        return False


def create_user(username: str, password: str, role: str = "viewer") -> None:
    if not _USER_RE.match(username):
        raise ValueError("Username must be 3-40 letters, digits, dot, dash or underscore.")
    if role not in ROLES:
        raise ValueError(f"Role must be one of {ROLES}.")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Password must be at least {MIN_PASSWORD} characters.")
    with db.session() as s:
        u = s.get(UserRow, username)
        if u:
            u.password_hash, u.role, u.failed_attempts, u.locked_until = hash_password(password), role, 0, None
        else:
            s.add(UserRow(username=username, password_hash=hash_password(password), role=role))
    db.record_audit("user_saved", "", "", role, user=username)


def user_count() -> int:
    with db.session() as s:
        return s.query(UserRow).count()


def authenticate(username: str, password: str) -> dict | None:
    """Return {'username', 'role'} or None. Same generic failure for unknown user / bad password / locked."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with db.session() as s:
        u = s.get(UserRow, username)
        if u is None:
            hash_password(password)                      # keep timing similar for unknown users
            return None
        if u.locked_until and u.locked_until > now:
            return None
        if verify_password(password, u.password_hash):
            u.failed_attempts, u.locked_until = 0, None
            ok = {"username": u.username, "role": u.role}
        else:
            u.failed_attempts = (u.failed_attempts or 0) + 1
            if u.failed_attempts >= MAX_FAILURES:
                u.locked_until, u.failed_attempts = now + timedelta(minutes=LOCK_MINUTES), 0
            ok = None
    db.record_audit("login_success" if ok else "login_failed", "", "", "OK" if ok else "FAILED", user=username[:40])
    return ok


def can(role: str, action: str) -> bool:
    need = {"view": "viewer", "confidential_evidence": "reviewer", "review": "reviewer", "admin": "admin"}[action]
    return ROLES.index(role) >= ROLES.index(need) if role in ROLES else False
