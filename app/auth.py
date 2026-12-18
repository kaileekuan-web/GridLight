"""Local accounts: scrypt password hashes, signed-cookie sessions, roles (admin, reviewer)."""
from __future__ import annotations

import hashlib
import hmac
import logging
import os
import secrets
import time
from typing import Any

from fastapi import HTTPException, Request

from . import config, db

log = logging.getLogger(__name__)
ROLES = ("admin", "reviewer")
_FAILS: dict[str, list[float]] = {}
MAX_FAILS, LOCK_S = 5, 60


class LoginRequired(Exception):
    def __init__(self, next_url: str) -> None:
        self.next_url = next_url


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, salt, dk = stored.split("$")
        cand = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
        return hmac.compare_digest(cand.hex(), dk)
    except ValueError:
        return False


def secret_key() -> str:
    env = os.environ.get("GRIDLIGHT_SECRET_KEY")
    if env:
        return env
    path = config.db_path().parent / ".secret"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip()


def create_user(username: str, display_name: str, password: str, role: str) -> int:
    if role not in ROLES:
        raise ValueError("invalid role")
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters.")
    if not username.strip() or not display_name.strip():
        raise ValueError("Username and display name are required.")
    with db.conn() as c:
        cur = c.execute("INSERT INTO users (username, display_name, password_hash, role, created_at) VALUES (?,?,?,?,?)",
                        (username.strip().lower(), display_name.strip(), hash_password(password), role, db.now()))
        return int(cur.lastrowid)


def list_users() -> list[dict[str, Any]]:
    with db.conn() as c:
        return [dict(r) for r in c.execute("SELECT id, username, display_name, role, active, created_at FROM users ORDER BY id")]


def set_active(user_id: int, active: bool) -> None:
    with db.conn() as c:
        c.execute("UPDATE users SET active=? WHERE id=?", (int(active), user_id))


def authenticate(username: str, password: str) -> dict[str, Any] | None:
    key = username.strip().lower()
    recent = [t for t in _FAILS.get(key, []) if time.time() - t < LOCK_S]
    _FAILS[key] = recent
    if len(recent) >= MAX_FAILS:
        raise HTTPException(429, f"Too many failed attempts. Try again in {LOCK_S} seconds.")
    with db.conn() as c:
        row = c.execute("SELECT * FROM users WHERE username=? AND active=1", (key,)).fetchone()
    if row is None or not verify_password(password, row["password_hash"]):
        _FAILS.setdefault(key, []).append(time.time())
        return None
    _FAILS.pop(key, None)
    return dict(row)


def seed_admin_from_env() -> None:
    """Create the first admin from env vars if no users exist. No default password is ever created."""
    with db.conn() as c:
        n = c.execute("SELECT COUNT(*) AS n FROM users").fetchone()["n"]
    if n:
        return
    user, pw = os.environ.get("GRIDLIGHT_ADMIN_USER"), os.environ.get("GRIDLIGHT_ADMIN_PASSWORD")
    if user and pw:
        create_user(user, user, pw, "admin")
        log.info("seeded admin account %r from environment", user)
    else:
        log.warning("No users exist and GRIDLIGHT_ADMIN_USER/GRIDLIGHT_ADMIN_PASSWORD are unset: "
                    "reviewer features are disabled until an admin is seeded.")


def current_user(request: Request) -> dict[str, Any] | None:
    uid = request.session.get("uid")
    if not uid:
        return None
    with db.conn() as c:
        row = c.execute("SELECT id, username, display_name, role FROM users WHERE id=? AND active=1", (uid,)).fetchone()
    return dict(row) if row else None


def require_user(request: Request, roles: tuple[str, ...] = ROLES) -> dict[str, Any]:
    u = current_user(request)
    if u is None:
        raise LoginRequired(request.url.path if request.method == "GET" else "/")
    if u["role"] not in roles:
        raise HTTPException(403, "Your role cannot do this.")
    return u
