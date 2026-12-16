import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any, Final

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token

from app.models.database import get_connection

PBKDF2_ITERATIONS: Final[int] = 260_000
TOKEN_TTL_SECONDS: Final[int] = 86_400
_PROCESS_FALLBACK_SECRET: Final[str] = secrets.token_urlsafe(32)
_bearer_scheme = HTTPBearer(auto_error=False)


class GoogleAuthNotConfiguredError(RuntimeError):
    """Raised when Google Sign-In is attempted without GOOGLE_CLIENT_ID set."""


def _get_signing_secret() -> bytes:
    secret = os.environ.get("APP_SECRET_KEY", "").strip() or _PROCESS_FALLBACK_SECRET
    return secret.encode("utf-8")


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode((encoded + padding).encode("ascii"))


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        PBKDF2_ITERATIONS,
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str | None) -> bool:
    """Constant-time verification of a plaintext password against a stored PBKDF2 hash."""
    if not stored_hash:
        return False
    try:
        algo, iter_str, salt_hex, expected_hex = stored_hash.split("$")
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except ValueError:
        return False

    computed = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(computed, expected)


def create_access_token(user: dict[str, Any], ttl_seconds: int = TOKEN_TTL_SECONDS) -> str:
    """Issue a stateless HMAC-SHA256 signed session token."""
    payload = {
        "user_id": int(user["id"]),
        "email": str(user["email"]),
        "full_name": str(user["full_name"]),
        "role": str(user["role"]),
        "exp": int(time.time()) + ttl_seconds,
    }
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    )
    sig = hmac.new(
        _get_signing_secret(),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).digest()
    return f"{payload_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> dict[str, Any]:
    """Verify HMAC-SHA256 signature and expiration of a session token."""
    try:
        payload_b64, sig_b64 = token.split(".", 1)
        expected_sig = hmac.new(
            _get_signing_secret(),
            payload_b64.encode("ascii"),
            hashlib.sha256,
        ).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(provided_sig, expected_sig):
            raise ValueError("Invalid token signature.")
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, KeyError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid authentication token.") from exc

    exp = payload.get("exp")
    if not isinstance(exp, int) or exp <= int(time.time()):
        raise ValueError("Authentication token has expired.")
    return payload


def get_google_auth_config() -> dict[str, Any]:
    """Return public runtime Google Sign-In client configuration."""
    client_id = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    return {
        "google_client_id": client_id,
        "google_enabled": bool(client_id),
    }


def verify_google_id_token(credential: str) -> dict[str, Any]:
    """Verify a Google Identity Services ID token against GOOGLE_CLIENT_ID."""
    client_id = get_google_auth_config()["google_client_id"]
    if not client_id:
        raise GoogleAuthNotConfiguredError(
            "Google Sign-In is not configured on this server. "
            "Set GOOGLE_CLIENT_ID and VITE_GOOGLE_CLIENT_ID to enable Google OAuth."
        )

    idinfo = google_id_token.verify_oauth2_token(
        credential,
        google_requests.Request(),
        client_id,
    )
    if not isinstance(idinfo, dict) or not idinfo.get("email") or not idinfo.get("sub"):
        raise ValueError("Google ID token did not include required email and subject claims.")
    return idinfo


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict[str, Any]:
    """FastAPI dependency returning the authenticated user record from Bearer token."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization Bearer token.",
        )

    try:
        claims = decode_access_token(credentials.credentials)
        user_id = int(claims["user_id"])
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc

    with get_connection() as conn:
        row = conn.execute(
            "SELECT id, full_name, email, role, auth_provider, email_verified FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account no longer exists.",
        )

    return {
        "id": int(row["id"]),
        "full_name": row["full_name"],
        "email": row["email"],
        "role": row["role"],
        "auth_provider": row["auth_provider"],
        "email_verified": bool(row["email_verified"]),
    }
