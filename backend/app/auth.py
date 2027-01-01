import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.config import Settings
from app.schemas import AuthUser, LoginRequest

SESSION_COOKIE_NAME = "pf_session"
logger = logging.getLogger(__name__)


def _b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def _secure_equals(left: str, right: str) -> bool:
    return hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def session_secret_id(secret: str) -> str:
    digest = hashlib.sha256(
        b"payablesflow-session-secret-id\0" + secret.encode("utf-8")
    ).hexdigest()
    return digest[:12]


def _sign(payload: str, secret: str) -> str:
    return hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).hexdigest()


def create_session_token(email: str, settings: Settings) -> str:
    payload = {
        "sub": email,
        "exp": int(time.time()) + settings.session_ttl_seconds,
    }
    encoded = _b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{encoded}.{_sign(encoded, settings.session_secret)}"


def _verify_session_token(token: str, settings: Settings) -> tuple[str | None, str]:
    try:
        encoded, signature = token.split(".", 1)
    except ValueError:
        return None, "malformed_token"

    try:
        expected = _sign(encoded, settings.session_secret)
    except (TypeError, UnicodeError):
        return None, "malformed_token"

    if not _secure_equals(signature, expected):
        return None, "invalid_signature"

    try:
        payload: Any = json.loads(_b64decode(encoded).decode("utf-8"))
    except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        return None, "malformed_payload"

    if not isinstance(payload, dict):
        return None, "malformed_payload"
    subject = payload.get("sub")
    expires = payload.get("exp")
    if (
        not isinstance(subject, str)
        or not isinstance(expires, int)
        or isinstance(expires, bool)
    ):
        return None, "invalid_claims"
    if expires <= int(time.time()):
        return None, "expired"
    if not _secure_equals(
        subject.strip().lower(), settings.demo_user_email.strip().lower()
    ):
        return None, "subject_mismatch"
    return subject, "ok"


def verify_session_token(token: str, settings: Settings) -> str | None:
    subject, _ = _verify_session_token(token, settings)
    return subject


def _use_partitioned_cookie(settings: Settings) -> bool:
    return settings.cookie_secure and settings.cookie_samesite == "none"


def log_auth_configuration(settings: Settings) -> None:
    logger.info(
        "Session auth configured: secret_id=%s cookie_secure=%s cookie_samesite=%s session_ttl_seconds=%s",
        session_secret_id(settings.session_secret),
        settings.cookie_secure,
        settings.cookie_samesite,
        settings.session_ttl_seconds,
    )


def validate_session_configuration(settings: Settings) -> tuple[bool, str]:
    token = create_session_token(settings.demo_user_email, settings)
    subject, reason = _verify_session_token(token, settings)
    if subject is None:
        logger.error(
            "Session auth self-check failed: reason=%s secret_id=%s",
            reason,
            session_secret_id(settings.session_secret),
        )
        return False, reason
    return True, "ok"


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def _log_auth_failure(request: Request, reason: str, settings: Settings) -> None:
    logger.warning(
        "Session authentication failed: reason=%s secret_id=%s method=%s path=%s",
        reason,
        session_secret_id(settings.session_secret),
        request.method,
        request.url.path,
    )


def get_current_user(
    request: Request, settings: Settings = Depends(get_app_settings)
) -> str:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        _log_auth_failure(request, "missing_cookie", settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    email, reason = _verify_session_token(token, settings)
    if email is None:
        _log_auth_failure(request, reason, settings)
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
    email_matches = _secure_equals(
        payload.email.strip().lower(), settings.demo_user_email.strip().lower()
    )
    password_matches = _secure_equals(payload.password, settings.demo_user_password)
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
        partitioned=_use_partitioned_cookie(settings),
    )
    logger.info(
        "Session issued: secret_id=%s", session_secret_id(settings.session_secret)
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
        partitioned=_use_partitioned_cookie(settings),
    )
    return {"message": "Signed out"}


@router.get("/me", response_model=AuthUser)
def me(email: str = Depends(get_current_user)) -> AuthUser:
    return AuthUser(email=email)
