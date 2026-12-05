"""Authentication, PBKDF2 password hashing, HS256 JWT, and HttpOnly session helpers."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import secrets
import sqlite3
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import jwt
from dotenv import load_dotenv
from fastapi import HTTPException, Request, Response, status

from .reminder_scheduler import _get_conn, init_db
from .schemas import UserPublic

_current_path = Path(__file__).resolve()
for _parent in list(_current_path.parents)[:5]:
    for _env_name in (".env.local", ".env"):
        _candidate = _parent / _env_name
        if _candidate.is_file():
            load_dotenv(_candidate, override=False)

_raw_secret = os.getenv("AUTH_SECRET_KEY", "").strip()
if not _raw_secret:
    logging.warning("AUTH_SECRET_KEY is not set; using ephemeral runtime secret.")
    _raw_secret = secrets.token_hex(32)
AUTH_SECRET_KEY = _raw_secret

JWT_ALGORITHM = "HS256"
JWT_EXPIRY_SECONDS = 7 * 24 * 60 * 60
AUTH_COOKIE_NAME = "travelbuddy_session"
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_and_validate_email(email: str) -> str:
    clean = (email or "").strip().lower()
    if not clean or not EMAIL_REGEX.match(clean):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Please enter a valid email address.",
        )
    return clean


def validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password must be between 8 and 128 characters.",
        )
    return password


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)
    return f"pbkdf2_sha256$600000${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iter_s, salt_hex, digest_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except Exception:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(actual, expected)


def _row_to_user_public(row: sqlite3.Row) -> UserPublic:
    return UserPublic(
        id=row["id"],
        email=row["email"],
        alerts_enabled=bool(row["alerts_enabled"]),
        created_at=row["created_at"],
    )


def register_user(email: str, password: str) -> UserPublic:
    init_db()
    clean_email = normalize_and_validate_email(email)
    valid_password = validate_password(password)
    user_id = str(uuid.uuid4())
    pw_hash = hash_password(valid_password)
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with _get_conn() as conn:
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (clean_email,)).fetchone()
        if existing is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )
        try:
            conn.execute(
                """
                INSERT INTO users (id, email, password_hash, alerts_enabled, created_at)
                VALUES (?, ?, ?, 1, ?)
                """,
                (user_id, clean_email, pw_hash, created_at),
            )
            conn.commit()
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            ) from exc
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()

    return _row_to_user_public(row)


def authenticate_user(email: str, password: str) -> UserPublic:
    init_db()
    clean_email = (email or "").strip().lower()
    if not clean_email or not password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    with _get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (clean_email,)).fetchone()

    if row is None or not verify_password(password, row["password_hash"]):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    return _row_to_user_public(row)


def create_access_token(user: UserPublic) -> str:
    now_ts = int(time.time())
    payload = {
        "sub": user.id,
        "email": user.email,
        "iat": now_ts,
        "exp": now_ts + JWT_EXPIRY_SECONDS,
    }
    return jwt.encode(payload, AUTH_SECRET_KEY, algorithm=JWT_ALGORITHM)


def set_auth_cookie(response: Response, token: str, request: Request) -> None:
    is_https = (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )
    response.set_cookie(
        key=AUTH_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        max_age=JWT_EXPIRY_SECONDS,
        path="/",
        secure=is_https,
    )


def clear_auth_cookie(response: Response) -> None:
    response.delete_cookie(
        key=AUTH_COOKIE_NAME,
        path="/",
        samesite="lax",
    )


def get_current_user(request: Request) -> UserPublic:
    init_db()
    token: str | None = None
    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    if not token:
        token = request.cookies.get(AUTH_COOKIE_NAME)

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        payload = jwt.decode(token, AUTH_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        user_id = str(payload.get("sub") or "").strip()
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
        ) from exc

    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
        )

    with _get_conn() as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found.",
        )
    return _row_to_user_public(row)
