import logging
from functools import lru_cache
from typing import Literal, Optional

from pydantic import ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)


class ConfigError(RuntimeError):
    """Raised at startup when required configuration is missing."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # Required, no default
    cookie_secret: str

    # agent: OpenAI Agents SDK loop. scripted: built-in script_bank lines, no network.
    # Unset means "agent" when OPENAI_API_KEY is set, else "scripted".
    reply_mode: Optional[Literal["agent", "scripted"]] = None
    openai_api_key: Optional[str] = None
    persona_model: str = "gpt-6-luna"
    agent_timeout_seconds: float = 25.0
    agent_max_turns: int = 4
    agent_max_response_chars: int = 300
    # Local trace UI (Arize Phoenix). Tracing is off when unset.
    phoenix_collector_endpoint: Optional[str] = None
    phoenix_project_name: str = "soulmatch"
    # Hosting. SITE_PASSWORD turns on the site-wide password gate. REQUIRE_SITE_PASSWORD makes
    # startup fail when it is missing, so a public deploy can never run open by mistake.
    site_password: Optional[str] = None
    require_site_password: bool = False
    cookie_secure: bool = False  # set true when served over https
    default_speed_multiplier: float = 6.0
    # Randomise reply timing (random factor, occasional long pause, typing time).
    reply_jitter: bool = True
    database_url: str = "sqlite:///data/soulmatch.db"
    # Where uploaded profile photos are stored (a persistent volume in production).
    upload_dir: str = "data/uploads"

    @field_validator("reply_mode", "phoenix_collector_endpoint", "site_password", mode="before")
    @classmethod
    def _blank_is_unset(cls, value: object) -> object:
        """`REPLY_MODE=` left empty in .env means "not set"."""
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def _resolve_reply_mode(self) -> "Settings":
        if self.require_site_password and not self.site_password:
            raise ValueError("REQUIRE_SITE_PASSWORD is on but SITE_PASSWORD is not set")
        if self.openai_api_key is not None and not self.openai_api_key.strip():
            self.openai_api_key = None
        if self.reply_mode is None:
            self.reply_mode = "agent" if self.openai_api_key else "scripted"
        elif self.reply_mode == "agent" and not self.openai_api_key:
            logger.warning("REPLY_MODE is 'agent' but OPENAI_API_KEY is not set; falling back to scripted mode")
            self.reply_mode = "scripted"
        return self


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        missing = [str(e["loc"][0]).upper() for e in exc.errors() if e["type"] == "missing"]
        if missing:
            raise ConfigError(
                "Missing required configuration value(s): " + ", ".join(missing)
                + ". Set them in the environment or in a .env file."
            ) from None
        raise ConfigError(f"Invalid configuration: {exc}") from None
