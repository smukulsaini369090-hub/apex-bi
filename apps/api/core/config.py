"""APEX BI backend configuration via pydantic-settings."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed environment settings with zero mandatory external SaaS secrets."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    apex_env: Literal["development", "test", "production"] = "development"
    apex_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    apex_api_host: str = "127.0.0.1"
    apex_api_port: int = Field(default=8000, ge=1, le=65535)
    apex_web_port: int = Field(default=3000, ge=1, le=65535)
    apex_cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    apex_workspace_root: Path = Path("./data/workspaces")
    apex_max_upload_mb: int = Field(default=250, ge=1, le=2048)
    apex_public_mode: bool = False
    apex_public_max_upload_mb: int = Field(default=50, ge=1, le=500)
    apex_public_session_ttl_hours: int = Field(default=24, ge=1, le=168)
    apex_public_rate_per_min: int = Field(default=120, ge=10, le=1000)
    apex_public_ai_per_min: int = Field(default=15, ge=1, le=120)
    apex_public_upload_per_min: int = Field(default=10, ge=1, le=60)
    apex_sql_timeout_ms: int = Field(default=15000, ge=100, le=60000)
    apex_sql_max_rows: int = Field(default=10000, ge=1, le=100000)
    apex_python_timeout_sec: int = Field(default=15, ge=1, le=120)
    apex_python_max_memory_mb: int = Field(default=1024, ge=128, le=16384)

    llm_provider: Literal["gemini", "openai_compat", "disabled"] = "gemini"
    llm_timeout_sec: int = Field(default=45, ge=5, le=180)
    llm_max_retries: int = Field(default=3, ge=0, le=6)
    dashboard_max_sql_concurrency: int = Field(default=4, ge=1, le=12)

    gemini_api_key: SecretStr | None = None
    gemini_api_keys: SecretStr | None = None
    gemini_fast_model: str = "gemini-3.5-flash-lite"
    gemini_reasoning_model: str = "gemini-3.5-flash-lite"

    openai_compat_base_url: str = "http://localhost:11434/v1"
    openai_compat_api_key: SecretStr | None = None
    openai_compat_model: str = "qwen2.5-coder:14b"
    openai_compat_fast_model: str | None = None
    openai_compat_reasoning_model: str | None = None

    @property
    def resolved_gemini_api_keys(self) -> list[str]:
        """Return deduplicated ordered pool of Gemini API keys (primary first)."""
        ordered: list[str] = []
        if self.gemini_api_key is not None:
            primary = self.gemini_api_key.get_secret_value().strip()
            if primary:
                ordered.append(primary)
        if self.gemini_api_keys is not None:
            for item in self.gemini_api_keys.get_secret_value().split(","):
                cleaned = item.strip()
                if cleaned and cleaned not in ordered:
                    ordered.append(cleaned)
        return ordered

    @property
    def resolved_openai_fast_model(self) -> str:
        return self.openai_compat_fast_model or self.openai_compat_model

    @property
    def resolved_openai_reasoning_model(self) -> str:
        return self.openai_compat_reasoning_model or self.openai_compat_model

    @field_validator("apex_workspace_root", mode="before")
    @classmethod
    def coerce_workspace_path(cls, value: str | Path) -> Path:
        return Path(value)

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.apex_cors_origins.split(",") if origin.strip()]

    @property
    def resolved_workspace_root(self) -> Path:
        return self.apex_workspace_root.expanduser().resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached runtime settings instance."""
    return Settings()
