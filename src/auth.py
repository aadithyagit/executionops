"""
auth.py — Password hashing, signed tokens, and RBAC for ExecutionOps.

Supports three roles:
  - viewer   : read-only access to incidents, analytics, KB, evaluations
  - operator : viewer permissions + create/analyze incidents, replay scenarios, ingest telemetry
  - approver : operator permissions + approve/reject remediation recommendations & simulate actions

Uses Python stdlib only (PBKDF2-HMAC-SHA256 + HS256 JWT tokens) to avoid
unnecessary binary dependencies while maintaining strong cryptographic primitives.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Dict, List, Optional, Set

from src.config import load_settings
from src.database import DEFAULT_DB_PATH, db_connection


class Role(str, Enum):
    VIEWER = "viewer"
    OPERATOR = "operator"
    APPROVER = "approver"


ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    Role.VIEWER.value: {
        "incidents:read",
        "analytics:read",
        "kb:read",
        "eval:read",
        "dependencies:read",
        "audit:read",
    },
    Role.OPERATOR.value: {
        "incidents:read",
        "incidents:write",
        "analyze:run",
        "telemetry:ingest",
        "simulator:run",
        "analytics:read",
        "kb:read",
        "eval:read",
        "dependencies:read",
        "audit:read",
    },
    Role.APPROVER.value: {
        "incidents:read",
        "incidents:write",
        "analyze:run",
        "telemetry:ingest",
        "simulator:run",
        "recommendations:approve",
        "remediation:simulate",
        "analytics:read",
        "kb:read",
        "eval:read",
        "dependencies:read",
        "audit:read",
    },
}

PBKDF2_ITERATIONS = 120_000


@dataclass(frozen=True)
class AuthenticatedUser:
    username: str
    display_name: str
    role: str
    permissions: Set[str]

    def has_permission(self, permission: str) -> bool:
        return permission in self.permissions


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def hash_password(password: str, salt: Optional[str] = None) -> str:
    """Hash a password with PBKDF2-HMAC-SHA256 and a random per-user salt."""
    if not password or len(password) < 6:
        raise ValueError("Password must be at least 6 characters long.")
    salt_hex = salt if salt else secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_hex.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt_hex}${derived}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash in constant time."""
    if not password or not stored_hash:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
    except ValueError:
        return False
    salt_hex, expected_hex = parts[2], parts[3]
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt_hex.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(derived, expected_hex)


def create_access_token(
    username: str,
    role: str,
    display_name: str,
    secret: Optional[str] = None,
    ttl_seconds: Optional[int] = None,
) -> str:
    """Mint a compact HS256 JWT token."""
    settings = load_settings()
    signing_secret = (secret or settings.auth_secret).encode("utf-8")
    now = int(time.time())
    exp = now + (ttl_seconds if ttl_seconds is not None else settings.token_ttl_seconds)

    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": username,
        "name": display_name,
        "role": role,
        "iat": now,
        "exp": exp,
        "jti": secrets.token_hex(8),
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(signing_secret, signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def verify_access_token(token: str, secret: Optional[str] = None) -> Optional[AuthenticatedUser]:
    """Validate signature and expiry of an HS256 JWT and return the user."""
    if not token or token.count(".") != 2:
        return None
    settings = load_settings()
    signing_secret = (secret or settings.auth_secret).encode("utf-8")
    header_b64, payload_b64, sig_b64 = token.split(".")
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = _b64url_encode(hmac.new(signing_secret, signing_input, hashlib.sha256).digest())
    if not hmac.compare_digest(sig_b64, expected_sig):
        return None
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    role = str(payload.get("role", ""))
    if role not in ROLE_PERMISSIONS:
        return None
    return AuthenticatedUser(
        username=str(payload.get("sub", "")),
        display_name=str(payload.get("name", payload.get("sub", ""))),
        role=role,
        permissions=ROLE_PERMISSIONS[role],
    )


def has_role_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def ensure_users_table(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create the users table if absent and seed demo RBAC accounts when demo mode is enabled."""
    with db_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                username      TEXT PRIMARY KEY,
                display_name  TEXT NOT NULL,
                role          TEXT NOT NULL CHECK(role IN ('viewer','operator','approver')),
                password_hash TEXT NOT NULL,
                is_demo       INTEGER NOT NULL DEFAULT 1,
                created_at    TEXT NOT NULL
            )
            """
        )
        # Seed demo accounts strictly when missing and demo mode is active.
        if load_settings().demo_mode:
            from datetime import datetime, timezone

            demo_accounts = [
                ("viewer", "Demo Viewer", Role.VIEWER.value, os.getenv("EXECUTIONOPS_DEMO_VIEWER_PASS", "viewer-demo-123")),
                ("operator", "Demo Operator", Role.OPERATOR.value, os.getenv("EXECUTIONOPS_DEMO_OPERATOR_PASS", "operator-demo-123")),
                ("approver", "Demo Approver", Role.APPROVER.value, os.getenv("EXECUTIONOPS_DEMO_APPROVER_PASS", "approver-demo-123")),
            ]
            now_iso = datetime.now(timezone.utc).isoformat()
            for username, display_name, role, raw_pass in demo_accounts:
                exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone()
                if not exists:
                    conn.execute(
                        """
                        INSERT INTO users (username, display_name, role, password_hash, is_demo, created_at)
                        VALUES (?, ?, ?, ?, 1, ?)
                        """,
                        (username, display_name, role, hash_password(raw_pass), now_iso),
                    )


def create_user(
    username: str,
    password: str,
    role: str,
    display_name: Optional[str] = None,
    is_demo: int = 0,
    db_path: Path = DEFAULT_DB_PATH,
) -> dict:
    """Register a user with validated role and salted PBKDF2 password hash."""
    clean_user = username.strip().lower()
    if not clean_user or len(clean_user) < 3:
        raise ValueError("Username must be at least 3 characters.")
    if role not in ROLE_PERMISSIONS:
        raise ValueError(f"Unsupported role '{role}'. Allowed: {sorted(ROLE_PERMISSIONS.keys())}")
    ensure_users_table(db_path)
    from datetime import datetime, timezone

    with db_connection(db_path) as conn:
        existing = conn.execute("SELECT 1 FROM users WHERE username = ?", (clean_user,)).fetchone()
        if existing:
            raise ValueError(f"User '{clean_user}' already exists.")
        conn.execute(
            """
            INSERT INTO users (username, display_name, role, password_hash, is_demo, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (clean_user, display_name or clean_user.title(), role, hash_password(password), int(is_demo), datetime.now(timezone.utc).isoformat()),
        )
    return {"username": clean_user, "display_name": display_name or clean_user.title(), "role": role}


def authenticate_user(username: str, password: str, db_path: Path = DEFAULT_DB_PATH) -> Optional[AuthenticatedUser]:
    """Authenticate a username/password pair against the database."""
    ensure_users_table(db_path)
    clean_user = username.strip().lower()
    with db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT username, display_name, role, password_hash FROM users WHERE username = ?",
            (clean_user,),
        ).fetchone()
    if not row:
        return None
    if not verify_password(password, row["password_hash"]):
        return None
    role = row["role"]
    return AuthenticatedUser(
        username=row["username"],
        display_name=row["display_name"],
        role=role,
        permissions=ROLE_PERMISSIONS[role],
    )


def list_demo_users() -> List[dict]:
    """Return metadata about the seeded demo RBAC accounts (without secrets in non-demo docs)."""
    return [
        {"username": "viewer", "role": Role.VIEWER.value, "description": "Read-only dashboard, analytics, KB, and evaluation access"},
        {"username": "operator", "role": Role.OPERATOR.value, "description": "Can analyze incidents, create records, ingest alerts, and run replays"},
        {"username": "approver", "role": Role.APPROVER.value, "description": "Can approve/reject remediation actions and trigger simulated rollbacks"},
    ]
