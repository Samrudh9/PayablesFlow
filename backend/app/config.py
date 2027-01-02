from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = Field(default="sqlite:///./payablesflow.db")
    auto_create_tables: bool = Field(default=True)

    mcp_bearer_token: str = Field(min_length=1)
    mcp_allowed_hosts: str = Field(default="127.0.0.1:*,localhost:*,[::1]:*")
    mcp_allowed_origins: str = Field(default="http://127.0.0.1:*,http://localhost:*,http://[::1]:*")
    mcp_workspace_slug: str = Field(default="demo", min_length=1, max_length=255)

    session_secret: str = Field(min_length=32)
    demo_user_email: str = Field(min_length=3, max_length=255)
    demo_user_password: str = Field(min_length=1, max_length=1024)
    cookie_secure: bool = Field(default=True)
    cookie_samesite: Literal["lax", "strict", "none"] = Field(default="lax")
    session_ttl_seconds: int = Field(default=28_800, gt=0)
    registration_rate_limit_max_attempts: int = Field(default=10, ge=1, le=1000)
    registration_rate_limit_window_seconds: int = Field(default=900, ge=1)

    cors_origins: str = Field(default="http://localhost:5173,http://127.0.0.1:5173")
    trusted_hosts: str = Field(default="127.0.0.1,localhost,testserver")

    @field_validator("session_secret", "demo_user_email", mode="before")
    @classmethod
    def strip_config_value(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def validate_cookie_settings(self) -> "Settings":
        if self.cookie_samesite == "none" and not self.cookie_secure:
            raise ValueError("COOKIE_SAMESITE=none requires COOKIE_SECURE=true")
        return self

    @property
    def sqlalchemy_database_url(self) -> str:
        return normalize_database_url(self.database_url)

    @property
    def allowed_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.mcp_allowed_hosts.split(",") if h.strip()]

    @property
    def allowed_origins_list(self) -> list[str]:
        return [o.strip() for o in self.mcp_allowed_origins.split(",") if o.strip()]

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def trusted_hosts_list(self) -> list[str]:
        return [h.strip() for h in self.trusted_hosts.split(",") if h.strip()] or ["*"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
