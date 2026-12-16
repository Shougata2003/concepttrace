from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.auth import create_access_token, hash_password, verify_password
from app.main import app


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    db_path = tmp_path / "auth_test.db"
    monkeypatch.setenv("CONCEPTTRACE_DB_PATH", str(db_path))
    monkeypatch.setenv("APP_SECRET_KEY", "test-secret-key-for-hmac-signing")
    with TestClient(app) as test_client:
        yield test_client


def test_password_hashing_uses_random_salts_and_verifies() -> None:
    h1 = hash_password("StrongPass123!")
    h2 = hash_password("StrongPass123!")
    assert h1 != h2
    assert h1.startswith("pbkdf2_sha256$")
    assert verify_password("StrongPass123!", h1) is True
    assert verify_password("WrongPass!", h1) is False


def test_signup_duplicate_email_and_login_flow(client: TestClient) -> None:
    signup_resp = client.post(
        "/api/auth/signup",
        json={
            "full_name": "Aanya Sharma",
            "email": "Aanya@Example.edu",
            "password": "Password123!",
            "role": "student",
        },
    )
    assert signup_resp.status_code == 201
    data = signup_resp.json()
    assert data["token_type"] == "bearer"
    assert data["access_token"]
    assert data["user"]["email"] == "aanya@example.edu"
    assert data["user"]["role"] == "student"
    assert data["user"]["auth_provider"] == "local"
    assert data["user"]["email_verified"] is True

    # Duplicate email rejected with 409.
    dup_resp = client.post(
        "/api/auth/signup",
        json={
            "full_name": "Another Aanya",
            "email": "aanya@example.edu",
            "password": "DifferentPassword123!",
            "role": "educator",
        },
    )
    assert dup_resp.status_code == 409

    # Wrong password rejected with 401.
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "aanya@example.edu", "password": "WrongPassword!"},
    )
    assert bad_login.status_code == 401

    # Valid login succeeds.
    ok_login = client.post(
        "/api/auth/login",
        json={"email": "aanya@example.edu", "password": "Password123!"},
    )
    assert ok_login.status_code == 200
    assert ok_login.json()["user"]["email"] == "aanya@example.edu"


def test_auth_me_validates_bearer_tokens(client: TestClient) -> None:
    # Missing token -> 401.
    assert client.get("/api/auth/me").status_code == 401

    signup = client.post(
        "/api/auth/signup",
        json={
            "full_name": "Prof. Rao",
            "email": "rao@college.edu",
            "password": "EducatorPass123!",
            "role": "educator",
        },
    ).json()
    token = signup["access_token"]

    me_resp = client.get(
        "/api/auth/me",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "rao@college.edu"
    assert me_resp.json()["role"] == "educator"

    # Tampered token -> 401.
    tampered = token[:-4] + "AAAA"
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code
        == 401
    )

    # Expired token -> 401.
    expired_token = create_access_token(signup["user"], ttl_seconds=-10)
    assert (
        client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"}).status_code
        == 401
    )


def test_google_auth_requires_config_and_verifies_mocked_id_token(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    unconfigured = client.post(
        "/api/auth/google",
        json={"credential": "mock-id-token", "role": "student"},
    )
    assert unconfigured.status_code == 400
    assert "GOOGLE_CLIENT_ID" in unconfigured.json()["detail"]

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-google-client-id.apps.googleusercontent.com")
    fake_claims = {
        "sub": "google-sub-12345",
        "email": "Maya.Dev@Gmail.com",
        "name": "Maya Dev",
        "email_verified": True,
    }
    with patch("app.core.auth.google_id_token.verify_oauth2_token", return_value=fake_claims):
        ok_resp = client.post(
            "/api/auth/google",
            json={"credential": "valid-google-jwt", "role": "student"},
        )
        assert ok_resp.status_code == 200
        payload = ok_resp.json()
        assert payload["user"]["email"] == "maya.dev@gmail.com"
        assert payload["user"]["auth_provider"] == "google"
        assert payload["user"]["email_verified"] is True

        # Verify session token works with /api/auth/me.
        me_resp = client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {payload['access_token']}"},
        )
        assert me_resp.status_code == 200
        assert me_resp.json()["email_verified"] is True

    with patch(
        "app.core.auth.google_id_token.verify_oauth2_token",
        side_effect=ValueError("Token expired"),
    ):
        bad_resp = client.post(
            "/api/auth/google",
            json={"credential": "bad-google-jwt", "role": "student"},
        )
        assert bad_resp.status_code == 401


def test_auth_config_reflects_google_client_id(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    disabled_resp = client.get("/api/auth/config")
    assert disabled_resp.status_code == 200
    assert disabled_resp.json() == {
        "google_client_id": "",
        "google_enabled": False,
    }

    monkeypatch.setenv("GOOGLE_CLIENT_ID", "  demo-client.apps.googleusercontent.com  ")
    enabled_resp = client.get("/api/auth/config")
    assert enabled_resp.status_code == 200
    assert enabled_resp.json() == {
        "google_client_id": "demo-client.apps.googleusercontent.com",
        "google_enabled": True,
    }


def test_signup_field_level_validation(client: TestClient) -> None:
    resp = client.post(
        "/api/auth/signup",
        json={
            "full_name": "A",
            "email": "not-an-email",
            "password": "short",
            "role": "student",
        },
    )
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert isinstance(detail, list)
    fields = {item["loc"][-1]: item["msg"] for item in detail}
    assert "full_name" in fields
    assert "email" in fields
    assert "password" in fields
    assert "8" in fields["password"]
