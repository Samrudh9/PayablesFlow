import base64
import hashlib
import hmac
import json
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.config import Settings
from app.schemas import AuthUser, LoginRequest

SESSION_COOKIE_NAME = "pf_session"


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _sign(payload: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).hexdigest()


def create_session_token(email: str, settings: Settings) -> str:
    payload = {
        "sub": email,
        "exp": int(time.time()) + settings.session_ttl_seconds,
    }
    encoded = _b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{encoded}.{_sign(encoded, settings.session_secret)}"


def verify_session_token(token: str, settings: Settings) -> str | None:
    try:
        encoded, signature = token.split(".", 1)
        expected = _sign(encoded, settings.session_secret)
        if not hmac.compare_digest(signature, expected):
            return None
        payload: Any = json.loads(_b64decode(encoded).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
        subject = payload.get("sub")
        expires = payload.get("exp")
        if not isinstance(subject, str) or not isinstance(expires, int):
            return None
        if expires <= int(time.time()):
            return None
        if not hmac.compare_digest(
            subject.strip().lower(), settings.demo_user_email.strip().lower()
        ):
            return None
        return subject
    except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_current_user(
    request: Request, settings: Settings = Depends(get_app_settings)
) -> str:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    email = verify_session_token(token, settings) if token else None
    if email is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    return email


router = APIRouter(prefix="/api/auth")


@router.post("/login", response_model=AuthUser)
def login(
    payload: LoginRequest,
    response: Response,
    settings: Settings = Depends(get_app_settings),
) -> AuthUser:
    email_matches = hmac.compare_digest(
        payload.email.strip().lower().encode("utf-8"),
        settings.demo_user_email.strip().lower().encode("utf-8"),
    )
    password_matches = hmac.compare_digest(
        payload.password.encode("utf-8"), settings.demo_user_password.encode("utf-8")
    )
    if not (email_matches and password_matches):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    token = create_session_token(settings.demo_user_email, settings)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
        path="/",
    )
    return AuthUser(email=settings.demo_user_email)


@router.post("/logout")
def logout(
    response: Response, settings: Settings = Depends(get_app_settings)
) -> dict[str, str]:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite=settings.cookie_samesite,
    )
    return {"message": "Signed out"}


@router.get("/me", response_model=AuthUser)
def me(email: str = Depends(get_current_user)) -> AuthUser:
    return AuthUser(email=email)
