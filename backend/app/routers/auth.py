"""Authentication endpoints for user registration and login."""

import hashlib
import hmac
import os
import secrets
import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from sqlalchemy import text

from app.db.session import engine

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    """User registration request."""
    full_name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    """User login request."""
    email: str
    password: str


class UserResponse(BaseModel):
    """User information response."""
    id: str
    full_name: str
    email: str
    role: str
    created_at: str


class AuthResponse(BaseModel):
    """Authentication response with token."""
    user: UserResponse
    token: str


_PBKDF2_ITERATIONS = 200_000


def _hash_password(password: str) -> str:
    """Hash password using PBKDF2-HMAC-SHA256 with a random salt."""
    salt = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode(), bytes.fromhex(salt), _PBKDF2_ITERATIONS
    ).hex()
    return f"pbkdf2${_PBKDF2_ITERATIONS}${salt}${digest}"


def _verify_password(password: str, stored: str) -> bool:
    """Verify a password against a stored PBKDF2 hash."""
    try:
        scheme, iterations, salt, digest = stored.split("$")
        if scheme != "pbkdf2":
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt), int(iterations)
        ).hex()
        return hmac.compare_digest(candidate, digest)
    except (ValueError, AttributeError):
        return False


def get_user_id_from_token(token: str | None) -> uuid.UUID | None:
    """Resolve a session token to a user id; returns None if invalid/expired."""
    if not token:
        return None
    try:
        with engine.begin() as conn:
            row = conn.execute(
                text("""
                    SELECT s.user_id FROM user_sessions s
                    WHERE s.token = :token AND s.expires_at > NOW() AT TIME ZONE 'utc'
                """),
                {"token": token},
            ).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def _generate_token() -> str:
    """Generate a random session token."""
    return secrets.token_urlsafe(32)


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
async def register(request: RegisterRequest) -> AuthResponse:
    """Register a new user."""
    # Validate input
    if len(request.password) < 6:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Şifre en az 6 karakter olmalıdır.",
        )
    if not request.email or "@" not in request.email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geçerli bir e-posta adresi girin.",
        )

    # Check if email already exists
    with engine.begin() as conn:
        existing = conn.execute(
            text("SELECT id FROM users WHERE email = :email"),
            {"email": request.email.lower()}
        ).fetchone()

        if existing:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Bu e-posta adresi zaten kayıtlı."
            )

        # Create user
        user_id = uuid.uuid4()
        password_hash = _hash_password(request.password)

        conn.execute(
            text("""
                INSERT INTO users (id, full_name, email, password_hash, role, created_at)
                VALUES (:id, :full_name, :email, :hash, 'student', NOW() AT TIME ZONE 'utc')
            """),
            {
                "id": user_id,
                "full_name": request.full_name,
                "email": request.email.lower(),
                "hash": password_hash,
            }
        )

        # Generate token
        token = _generate_token()

        # Store token (simple session - in production use Redis)
        conn.execute(
            text("""
                INSERT INTO user_sessions (user_id, token, expires_at)
                VALUES (:user_id, :token, NOW() AT TIME ZONE 'utc' + INTERVAL '7 days')
            """),
            {"user_id": user_id, "token": token}
        )

    return AuthResponse(
        user=UserResponse(
            id=str(user_id),
            full_name=request.full_name,
            email=request.email,
            role="student",
            created_at=datetime.now(timezone.utc).isoformat(),
        ),
        token=token
    )


@router.post("/login", response_model=AuthResponse)
async def login(request: LoginRequest) -> AuthResponse:
    """Login with email and password."""
    with engine.begin() as conn:
        # Find user
        user = conn.execute(
            text("SELECT id, full_name, email, password_hash, role FROM users WHERE email = :email"),
            {"email": request.email.lower()}
        ).fetchone()

        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Geçersiz e-posta veya şifre."
            )

        # Verify password (PBKDF2; eski SHA256 hash'leri de kabul et)
        password_ok = _verify_password(request.password, user[3])
        legacy_ok = False
        if not password_ok and "$" not in user[3]:
            # Eski format: düz SHA256 hex digest
            legacy_ok = hmac.compare_digest(
                hashlib.sha256(request.password.encode()).hexdigest(), user[3]
            )
        if not (password_ok or legacy_ok):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Geçersiz e-posta veya şifre."
            )

        # Eski hash'i PBKDF2 ile değiştir (şeffaf yükseltme)
        if legacy_ok:
            conn.execute(
                text("UPDATE users SET password_hash = :h WHERE id = :id"),
                {"h": _hash_password(request.password), "id": user[0]},
            )

        # Generate token
        token = _generate_token()

        # Store token (eski oturumları temizle, yenisini ekle)
        conn.execute(
            text("DELETE FROM user_sessions WHERE user_id = :user_id"),
            {"user_id": user[0]},
        )
        conn.execute(
            text("""
                INSERT INTO user_sessions (user_id, token, expires_at)
                VALUES (:user_id, :token, NOW() AT TIME ZONE 'utc' + INTERVAL '7 days')
            """),
            {"user_id": user[0], "token": token}
        )

    return AuthResponse(
        user=UserResponse(
            id=str(user[0]),
            full_name=user[1],
            email=user[2],
            role=user[4],
            created_at="",  # Will be filled from DB in production
        ),
        token=token
    )


@router.post("/logout")
async def logout(token: str) -> dict:
    """Logout by invalidating the token."""
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM user_sessions WHERE token = :token"),
            {"token": token}
        )

    return {"status": "logged_out"}


@router.get("/me", response_model=UserResponse)
async def get_current_user(token: str) -> UserResponse:
    """Get current user from token."""
    with engine.begin() as conn:
        # Find session
        session = conn.execute(
            text("""
                SELECT u.id, u.full_name, u.email, u.role, u.created_at
                FROM user_sessions s
                JOIN users u ON s.user_id = u.id
                WHERE s.token = :token AND s.expires_at > NOW() AT TIME ZONE 'utc'
            """),
            {"token": token}
        ).fetchone()

        if not session:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Geçersiz veya süresi dolmuş oturum."
            )

    return UserResponse(
        id=str(session[0]),
        full_name=session[1],
        email=session[2],
        role=session[3],
        created_at=session[4].isoformat() if session[4] else "",
    )
