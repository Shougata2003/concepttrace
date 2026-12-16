import re
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.core.auth import (
    GoogleAuthNotConfiguredError,
    create_access_token,
    get_current_user,
    get_google_auth_config,
    hash_password,
    verify_google_id_token,
    verify_password,
)
from app.models.database import get_connection, utc_now_iso
from app.models.schemas import (
    AuthConfigResponse,
    AuthResponse,
    GoogleAuthRequest,
    SignInRequest,
    SignUpRequest,
    UserProfile,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(email: str) -> str:
    cleaned = email.strip().lower()
    if not _EMAIL_RE.match(cleaned) or len(cleaned) > 254:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please provide a valid email address.",
        )
    return cleaned


def _row_to_user_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": int(row["id"]),
        "full_name": row["full_name"],
        "email": row["email"],
        "role": row["role"],
        "auth_provider": row["auth_provider"],
        "email_verified": bool(row["email_verified"]),
    }


@router.get("/config", response_model=AuthConfigResponse)
def auth_config() -> AuthConfigResponse:
    """Expose non-secret runtime OAuth availability to the frontend."""
    return AuthConfigResponse(**get_google_auth_config())


@router.post("/signup", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def sign_up(payload: SignUpRequest) -> AuthResponse:
    full_name = payload.full_name.strip()
    email = payload.email.strip().lower()
    field_errors: list[dict[str, Any]] = []

    if len(full_name) < 2 or len(full_name) > 80:
        field_errors.append(
            {
                "loc": ["body", "full_name"],
                "msg": "Full name must be between 2 and 80 characters.",
                "type": "value_error",
            }
        )
    if not _EMAIL_RE.match(email) or len(email) > 254:
        field_errors.append(
            {
                "loc": ["body", "email"],
                "msg": "Please provide a valid email address.",
                "type": "value_error",
            }
        )
    if len(payload.password) < 8:
        field_errors.append(
            {
                "loc": ["body", "password"],
                "msg": "Password must be at least 8 characters long.",
                "type": "value_error",
            }
        )
    elif len(payload.password) > 128:
        field_errors.append(
            {
                "loc": ["body", "password"],
                "msg": "Password cannot exceed 128 characters.",
                "type": "value_error",
            }
        )

    if field_errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=field_errors,
        )

    password_hash = hash_password(payload.password)
    created_at = utc_now_iso()

    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email = ?",
            (email,),
        ).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )

        cursor = conn.execute(
            """
            INSERT INTO users (
                full_name, email, password_hash, auth_provider,
                google_sub, role, email_verified, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (full_name, email, password_hash, "local", None, payload.role, 1, created_at),
        )
        user_id = int(cursor.lastrowid)

    user = {
        "id": user_id,
        "full_name": full_name,
        "email": email,
        "role": payload.role,
        "auth_provider": "local",
        "email_verified": True,
    }
    token = create_access_token(user)
    return AuthResponse(access_token=token, user=UserProfile(**user))


@router.post("/login", response_model=AuthResponse)
def sign_in(payload: SignInRequest) -> AuthResponse:
    email = _normalize_email(payload.email)
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (email,),
        ).fetchone()

    if row is None or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    user = _row_to_user_dict(row)
    token = create_access_token(user)
    return AuthResponse(access_token=token, user=UserProfile(**user))


@router.post("/google", response_model=AuthResponse)
def google_sign_in(payload: GoogleAuthRequest) -> AuthResponse:
    try:
        idinfo = verify_google_id_token(payload.credential)
    except GoogleAuthNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Google ID token: {exc}",
        ) from exc

    email = _normalize_email(str(idinfo["email"]))
    google_sub = str(idinfo["sub"])
    full_name = str(idinfo.get("name") or email.split("@")[0]).strip()
    email_verified = 1 if idinfo.get("email_verified") else 0

    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ? OR google_sub = ?",
            (email, google_sub),
        ).fetchone()

        if row is None:
            cursor = conn.execute(
                """
                INSERT INTO users (
                    full_name, email, password_hash, auth_provider,
                    google_sub, role, email_verified, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    full_name,
                    email,
                    None,
                    "google",
                    google_sub,
                    payload.role,
                    email_verified,
                    utc_now_iso(),
                ),
            )
            user_id = int(cursor.lastrowid)
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        else:
            conn.execute(
                """
                UPDATE users
                SET google_sub = COALESCE(google_sub, ?),
                    email_verified = MAX(email_verified, ?)
                WHERE id = ?
                """,
                (google_sub, email_verified, int(row["id"])),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (int(row["id"]),)).fetchone()

    assert row is not None
    user = _row_to_user_dict(row)
    token = create_access_token(user)
    return AuthResponse(access_token=token, user=UserProfile(**user))


@router.get("/me", response_model=UserProfile)
def get_me(current_user: dict[str, Any] = Depends(get_current_user)) -> UserProfile:
    return UserProfile(**current_user)
