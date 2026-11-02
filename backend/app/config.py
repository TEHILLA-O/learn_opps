"""Runtime configuration.

Secrets come from the environment. Values in `.env.example` are local demonstration
defaults and must not be reused outside a private workstation.
"""

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    env: str = Field(default="development", validation_alias=AliasChoices("LEARNOPS_ENV", "ENV"))
    secret_key: str = Field(default="dev-only-change-me", validation_alias="LEARNOPS_SECRET_KEY")
    public_base_url: str = Field(
        default="http://localhost:5173", validation_alias="LEARNOPS_PUBLIC_BASE_URL"
    )
    database_url: str = Field(
        default="sqlite:///./var/learnops.db", validation_alias="LEARNOPS_DATABASE_URL"
    )
    auto_seed: bool = Field(default=True, validation_alias="LEARNOPS_AUTO_SEED")
    dev_login: bool = Field(default=False, validation_alias="LEARNOPS_DEV_LOGIN")
    dev_login_secret: str = Field(default="", validation_alias="LEARNOPS_DEV_LOGIN_SECRET")
    cookie_secure: bool = Field(default=False, validation_alias="LEARNOPS_COOKIE_SECURE")
    cookie_samesite: str = Field(default="lax", validation_alias="LEARNOPS_COOKIE_SAMESITE")
    bootstrap_token: str = Field(default="", validation_alias="LEARNOPS_BOOTSTRAP_TOKEN")
    moodle_browser_base: str = Field(
        default="http://localhost:8080",
        validation_alias=AliasChoices("MOODLE_BROWSER_BASE", "LEARNOPS_MOODLE_BROWSER_BASE"),
    )
    moodle_server_base: str = Field(
        default="http://localhost:8080",
        validation_alias=AliasChoices("MOODLE_SERVER_BASE", "LEARNOPS_MOODLE_SERVER_BASE"),
    )
    lrs_base_url: str = Field(
        default="http://localhost:8081",
        validation_alias=AliasChoices("LRS_BASE_URL", "LEARNOPS_LRS_BASE_URL"),
    )
    lrs_api_key: str = Field(default="learnops_lrs_key", validation_alias="LRS_API_KEY")
    lrs_api_secret: str = Field(default="learnops_lrs_secret", validation_alias="LRS_API_SECRET")
    lrs_xapi_version: str = Field(default="2.0.0", validation_alias="LRS_XAPI_VERSION")
    key_dir: str = Field(default="", validation_alias="LEARNOPS_KEY_DIR")
    access_token_ttl_seconds: int = 60 * 60 * 8
    lti_state_ttl_seconds: int = 600
    launch_ticket_ttl_seconds: int = 90
    clock_skew_seconds: int = 30
    worker_interval_seconds: float = Field(default=5.0, validation_alias="LEARNOPS_WORKER_INTERVAL")
    worker_enabled: bool = Field(default=True, validation_alias="LEARNOPS_WORKER_ENABLED")
    cors_origins: str = Field(
        default="http://localhost:5173,http://127.0.0.1:5173",
        validation_alias="LEARNOPS_CORS_ORIGINS",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]

    @property
    def resolved_key_dir(self) -> Path:
        if self.key_dir:
            return Path(self.key_dir)
        return BACKEND_ROOT / "var" / "keys"

    @property
    def sqlite_path(self) -> Path | None:
        if self.database_url.startswith("sqlite:///"):
            raw = self.database_url.removeprefix("sqlite:///")
            path = Path(raw)
            if not path.is_absolute():
                path = BACKEND_ROOT / path
            return path
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
