from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.api import health_router, router as api_router
from app.auth import (
    RegistrationRateLimiter,
    log_auth_configuration,
    router as auth_router,
    validate_session_configuration,
)
from app.config import Settings, get_settings
from app.db import configure_database
from app.mcp_server import (
    BearerAuthMiddleware,
    MCPPathNormalizationMiddleware,
    build_mcp_app,
    build_mcp_server,
)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    log_auth_configuration(settings)
    valid, reason = validate_session_configuration(settings)
    if not valid:
        raise RuntimeError(f"Session authentication self-check failed: {reason}")
    database = configure_database(settings)

    mcp = build_mcp_server(settings.mcp_workspace_slug)
    mcp_app = build_mcp_app(
        mcp,
        allowed_hosts=settings.allowed_hosts_list,
        allowed_origins=settings.allowed_origins_list,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.auto_create_tables:
            database.migrate()
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="PayablesFlow", version="0.3.0", lifespan=lifespan)
    app.state.settings = settings
    app.state.database = database
    app.state.registration_rate_limiter = RegistrationRateLimiter(
        settings.registration_rate_limit_max_attempts,
        settings.registration_rate_limit_window_seconds,
    )

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts_list)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(api_router)
    app.mount(
        "/mcp",
        BearerAuthMiddleware(mcp_app, settings.mcp_bearer_token),
        name="mcp",
    )
    app.add_middleware(MCPPathNormalizationMiddleware)
    return app
