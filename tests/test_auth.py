"""Tests for password hashing, HS256 JWT tokens, and RBAC enforcement."""

import time
import pytest

from src.auth import (
    Role,
    authenticate_user,
    create_access_token,
    create_user,
    ensure_users_table,
    has_role_permission,
    hash_password,
    verify_access_token,
    verify_password,
)
from src.database import initialize_database


class TestPasswordHashing:
    def test_hash_and_verify_roundtrip(self):
        hashed = hash_password("strong-pass-42")
        assert hashed.startswith("pbkdf2_sha256$")
        assert "strong-pass-42" not in hashed
        assert verify_password("strong-pass-42", hashed) is True
        assert verify_password("wrong-pass-42", hashed) is False

    def test_unique_salts_produce_different_hashes(self):
        assert hash_password("same-secret") != hash_password("same-secret")

    def test_short_password_rejected(self):
        with pytest.raises(ValueError):
            hash_password("123")


class TestJWTAndRBAC:
    def test_token_roundtrip_and_tamper_detection(self):
        tok = create_access_token("alice", Role.APPROVER.value, "Alice", secret="test-secret-key", ttl_seconds=60)
        user = verify_access_token(tok, secret="test-secret-key")
        assert user is not None
        assert user.username == "alice"
        assert user.role == Role.APPROVER.value
        assert user.has_permission("recommendations:approve")

        assert verify_access_token(tok, secret="other-secret") is None
        assert verify_access_token(tok + "x", secret="test-secret-key") is None

    def test_expired_token_rejected(self):
        tok = create_access_token("bob", Role.VIEWER.value, "Bob", secret="test-secret-key", ttl_seconds=-1)
        assert verify_access_token(tok, secret="test-secret-key") is None

    def test_role_permission_matrix(self):
        assert has_role_permission("viewer", "incidents:read") is True
        assert has_role_permission("viewer", "incidents:write") is False
        assert has_role_permission("operator", "incidents:write") is True
        assert has_role_permission("operator", "recommendations:approve") is False
        assert has_role_permission("approver", "recommendations:approve") is True
        assert has_role_permission("approver", "remediation:simulate") is True

    def test_user_creation_and_authentication(self, tmp_path):
        db = tmp_path / "auth_test.db"
        initialize_database(db)
        ensure_users_table(db)
        create_user("engineer1", "safe-pass-99", "operator", "Engineer One", db_path=db)

        ok = authenticate_user("engineer1", "safe-pass-99", db_path=db)
        assert ok is not None and ok.role == "operator"
        assert authenticate_user("engineer1", "wrong-pass", db_path=db) is None

        with pytest.raises(ValueError):
            create_user("engineer1", "another-pass", "viewer", db_path=db)
