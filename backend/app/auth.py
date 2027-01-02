import base64
import hashlib
import hmac
import json
import logging
import math
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app import services
from app.config import Settings
from app.db import get_db
from app.models import User
from app.schemas import AuthUser, LoginRequest, RegisterRequest

SESSION_COOKIE_NAME = "pf_session"
logger = logging.getLogger(__name__)
_password_hasher = PasswordHasher()
_dummy_password_hash: str | None = None


class RegistrationRateLimiter:
    def __init__(self, max_attempts: int, window_seconds: int) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self._attempts: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> int | None:
        """Record an attempt. Return retry seconds when the limit is exceeded."""
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            attempts = self._attempts.setdefault(key, deque())
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if len(attempts) >= self.max_attempts:
                retry_after = max(1, math.ceil(attempts[0] + self.window_seconds - now))
                return retry_after
            attempts.append(now)
            if len(self._attempts) > 1000:
                stale = [
                    bucket_key
                    for bucket_key, bucket in self._attempts.items()
                    if not bucket or bucket[-1] <= cutoff
                ]
                for bucket_key in stale:
                    self._attempts.pop(bucket_key, None)
            return None


def hash_password(password: str) -> str:
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def _verify_dummy_password(password: str) -> None:
    global _dummy_password_hash
    if _dummy_password_hash is None:
        _dummy_password_hash = _password_hasher.hash("payablesflow-dummy-password")
    try:
        _password_hasher.verify(_dummy_password_hash, password)
    except (VerificationError, InvalidHashError):
        pass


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


def create_session_token(
    email: str,
    settings: Settings,
    *,
    user_id: int | None = None,
    workspace_id: int | None = None,
) -> str:
    payload: dict[str, Any] = {
        "sub": email,
        "exp": int(time.time()) + settings.session_ttl_seconds,
    }
    if user_id is not None:
        payload["uid"] = user_id
    if workspace_id is not None:
        payload["wid"] = workspace_id
    encoded = _b64encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    return f"{encoded}.{_sign(encoded, settings.session_secret)}"


def _decode_session_token(token: str, settings: Settings) -> tuple[dict[str, Any] | None, str]:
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
        or not subject.strip()
        or not isinstance(expires, int)
        or isinstance(expires, bool)
    ):
        return None, "invalid_claims"

    user_id = payload.get("uid")
    workspace_id = payload.get("wid")
    if (user_id is None) != (workspace_id is None):
        return None, "invalid_claims"
    if user_id is not None and (
        not isinstance(user_id, int)
        or isinstance(user_id, bool)
        or user_id <= 0
        or not isinstance(workspace_id, int)
        or isinstance(workspace_id, bool)
        or workspace_id <= 0
    ):
        return None, "invalid_claims"

    if expires <= int(time.time()):
        return None, "expired"
    return payload, "ok"


def _verify_session_token(token: str, settings: Settings) -> tuple[str | None, str]:
    payload, reason = _decode_session_token(token, settings)
    if payload is None:
        return None, reason
    subject = payload["sub"]
    if payload.get("uid") is not None:
        return subject, "ok"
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


def _set_session_cookie(response: Response, token: str, settings: Settings) -> None:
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


@dataclass(frozen=True)
class SessionPrincipal:
    email: str
    workspace_id: int
    user_id: int | None = None
    is_demo: bool = False


def get_current_user(
    request: Request,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> SessionPrincipal:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        _log_auth_failure(request, "missing_cookie", settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    payload, reason = _decode_session_token(token, settings)
    if payload is None:
        _log_auth_failure(request, reason, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    user_id = payload.get("uid")
    workspace_id = payload.get("wid")
    if user_id is not None:
        user = db.get(User, user_id)
        if user is None or not _secure_equals(
            services.normalize_email(user.email),
            services.normalize_email(payload["sub"]),
        ):
            _log_auth_failure(request, "user_not_found", settings)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )
        if not services.user_belongs_to_workspace(db, user.id, workspace_id):
            _log_auth_failure(request, "workspace_mismatch", settings)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authentication required",
            )
        return SessionPrincipal(
            email=user.email,
            workspace_id=workspace_id,
            user_id=user.id,
            is_demo=False,
        )

    if not _secure_equals(
        payload["sub"].strip().lower(),
        settings.demo_user_email.strip().lower(),
    ):
        _log_auth_failure(request, "subject_mismatch", settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    workspace = services.get_or_create_demo_workspace(db)
    return SessionPrincipal(
        email=settings.demo_user_email,
        workspace_id=workspace.id,
        is_demo=True,
    )


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        first = forwarded.split(",")[0].strip()
        if first:
            return first[:128]
    return request.client.host if request.client else "unknown"


router = APIRouter(prefix="/api/auth")


@router.post("/login", response_model=AuthUser)
def login(
    payload: LoginRequest,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AuthUser:
    normalized_email = services.normalize_email(payload.email)
    demo_email_matches = _secure_equals(
        normalized_email, services.normalize_email(settings.demo_user_email)
    )
    if demo_email_matches and _secure_equals(payload.password, settings.demo_user_password):
        services.get_or_create_demo_workspace(db)
        token = create_session_token(settings.demo_user_email, settings)
        _set_session_cookie(response, token, settings)
        logger.info(
            "Session issued: secret_id=%s mode=demo", session_secret_id(settings.session_secret)
        )
        return AuthUser(email=settings.demo_user_email)

    user = services.get_user_by_email(db, normalized_email)
    if user is not None and verify_password(payload.password, user.password_hash):
        workspace = services.get_primary_workspace_for_user(db, user.id)
        if workspace is not None:
            token = create_session_token(
                user.email,
                settings,
                user_id=user.id,
                workspace_id=workspace.id,
            )
            _set_session_cookie(response, token, settings)
            logger.info(
                "Session issued: secret_id=%s user_id=%s workspace_id=%s",
                session_secret_id(settings.session_secret),
                user.id,
                workspace.id,
            )
            return AuthUser(email=user.email)
    if user is None:
        _verify_dummy_password(payload.password)
    logger.warning(
        "Login rejected: secret_id=%s",
        session_secret_id(settings.session_secret),
    )
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid email or password",
    )


@router.post("/register", response_model=AuthUser, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
    db: Session = Depends(get_db),
) -> AuthUser:
    limiter: RegistrationRateLimiter = request.app.state.registration_rate_limiter
    retry_after = limiter.check(_client_ip(request))
    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts. Please try again later.",
            headers={"Retry-After": str(retry_after)},
        )

    normalized_email = services.normalize_email(payload.email)
    if _secure_equals(
        normalized_email, services.normalize_email(settings.demo_user_email)
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    password_hash = hash_password(payload.password)
    try:
        user, workspace = services.create_account(
            db,
            email=normalized_email,
            full_name=payload.full_name,
            business_name=payload.business_name,
            password_hash=password_hash,
        )
    except services.DuplicateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    token = create_session_token(
        user.email,
        settings,
        user_id=user.id,
        workspace_id=workspace.id,
    )
    _set_session_cookie(response, token, settings)
    logger.info(
        "Account registered: user_id=%s workspace_id=%s",
        user.id,
        workspace.id,
    )
    return AuthUser(email=user.email)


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
def me(principal: SessionPrincipal = Depends(get_current_user)) -> AuthUser:
    return AuthUser(email=principal.email)
