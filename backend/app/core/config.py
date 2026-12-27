"""Application configuration loaded from backend/.env via Pydantic Settings."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

BACKEND_DIR = Path(__file__).resolve().parents[2]
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    """Typed runtime settings for Myosotis x USA Squad backend."""

    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Myosotis x USA Squad API"
    app_env: str = "local"
    app_timezone: str = "Asia/Jakarta"
    app_currency: str = "IDR"

    # Database config. Prefer DATABASE_URL for managed Postgres (Neon/Render).
    # DATABASE_URL may contain credentials and must never be logged.
    database_url: SecretStr = Field(default=SecretStr(""))
    db_host: str = "localhost"
    db_port: int = Field(default=5432, ge=1, le=65535)
    db_name: str = "myosotis_usa_squad"
    db_user: str = "postgres"
    db_password: SecretStr = Field(default=SecretStr(""))
    # Optional SSL mode for discrete DB_* config (e.g. "require" for Neon).
    db_sslmode: str = ""

    # SQLAlchemy pool (conservative defaults for one small Render Free + Neon Free).
    db_pool_size: int = Field(default=2, ge=1, le=20)
    db_max_overflow: int = Field(default=0, ge=0, le=20)
    db_pool_timeout_seconds: int = Field(default=30, ge=1, le=120)

    # Auth/CSRF security (secrets must come from environment/.env, never source code)
    session_secret_key: SecretStr = Field(default=SecretStr(""))
    csrf_secret_key: SecretStr = Field(default=SecretStr(""))
    allowed_origins: str = Field(
        default="http://localhost:3000,http://127.0.0.1:3000,http://localhost:8000,http://127.0.0.1:8000"
    )

    # Link ringkasan eksekutif tanpa login. Kosong = fitur mati.
    executive_share_token: SecretStr = Field(default=SecretStr(""))

    # AI / OpenRouter (Phase F) - server-side only. Never expose to frontend/logs/audit.
    openrouter_api_key: SecretStr = Field(default=SecretStr(""))
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    # Legacy single-model field (kept for backward compat parsing only; runtime must not silently fallback to it).
    openrouter_model: str = ""
    # Per-agent model IDs (Owner-approved). Runtime selects by agent_key; no frontend override.
    openrouter_model_char: str = ""
    openrouter_model_ran: str = ""
    openrouter_model_racha: str = ""
    openrouter_timeout_seconds: float = Field(default=20.0, gt=0, le=120)
    openrouter_max_retries: int = Field(default=1, ge=0, le=2)
    openrouter_app_name: str = "Myosotis x USA Squad"
    openrouter_site_url: str = ""
    # Pricing guard: do not guess prices/FX. Paid requests stay blocked until explicitly validated.
    openrouter_pricing_validated: bool = False
    openrouter_pricing_source: str = ""
    openrouter_pricing_validated_at: str = ""
    # Legacy global pricing fields (deprecated; runtime uses per-model pricing map).
    openrouter_price_input_idr_per_1m: float | None = None
    openrouter_price_output_idr_per_1m: float | None = None
    # Per-model pricing map JSON keyed by model ID.
    # Example shape: {"openai/gpt-6-luna":{"input_usd_per_1m":0.1,"output_usd_per_1m":0.5}}
    openrouter_model_pricing_json: str = ""
    # FX validation (USD->IDR) for cost calculation. No guessed values.
    openrouter_fx_usd_idr: float | None = None
    openrouter_fx_source: str = ""
    openrouter_fx_validated_at: str = ""
    # Conservative safety buffer for FX/rounding/provider variance (e.g. 0.20 = 20%).
    openrouter_pricing_safety_buffer_pct: float = Field(default=0.20, ge=0.0, le=1.0)
    # Conservative preflight max output tokens used for max-cost estimation before provider call.
    openrouter_max_estimated_output_tokens: int = Field(default=1024, ge=1, le=32768)

    @field_validator("allowed_origins")
    @classmethod
    def _validate_allowed_origins(cls, value: str) -> str:
        # Keep explicit allowlist format; runtime parser will reject wildcard/invalid entries.
        return value.strip()

    def has_database_password(self) -> bool:
        """Return True when a non-empty database password is configured."""
        if self.database_url.get_secret_value().strip():
            return True
        return bool(self.db_password.get_secret_value().strip())

    def get_session_secret(self) -> str:
        return self.session_secret_key.get_secret_value().strip()

    def get_csrf_secret(self) -> str:
        # Prefer dedicated CSRF secret; fallback to session secret only if explicitly configured.
        csrf = self.csrf_secret_key.get_secret_value().strip()
        if csrf:
            return csrf
        return self.get_session_secret()

    def has_openrouter_api_key(self) -> bool:
        return bool(self.openrouter_api_key.get_secret_value().strip())

    def get_openrouter_api_key(self) -> str:
        return self.openrouter_api_key.get_secret_value().strip()

    def openrouter_base_url_normalized(self) -> str:
        return self.openrouter_base_url.rstrip("/")

    def allowed_origins_list(self) -> list[str]:
        raw = self.allowed_origins.strip()
        if not raw:
            return []
        origins: list[str] = []
        for item in raw.split(","):
            origin = item.strip()
            if not origin:
                continue
            if origin == "*":
                raise ValueError("Wildcard origin is not allowed.")
            origins.append(origin)
        # de-duplicate while preserving order
        seen: set[str] = set()
        result: list[str] = []
        for origin in origins:
            if origin not in seen:
                seen.add(origin)
                result.append(origin)
        return result

    @staticmethod
    def _normalize_database_driver(drivername: str) -> str:
        if drivername in {"postgres", "postgresql"}:
            return "postgresql+psycopg"
        if drivername == "postgresql+psycopg":
            return drivername
        # Allow explicit psycopg driver variants only; reject unknown drivers safely.
        if drivername.startswith("postgresql+"):
            return drivername
        raise ValueError("Unsupported database URL driver.")

    @staticmethod
    def _redact_database_url_error(exc: Exception) -> str:
        # Never include raw URL/credentials in error messages.
        return "Invalid DATABASE_URL configuration."

    @staticmethod
    def _is_production_env(app_env: str) -> bool:
        return (app_env or "").strip().lower() == "production"

    def build_database_url(self) -> URL:
        """Build a SQLAlchemy connection URL for PostgreSQL using Psycopg 3.

        Production (fail-hard): requires explicit DATABASE_URL, no DB_* fallback,
        requires DB_SSLMODE=require and final URL sslmode=require, and only allows
        the postgresql+psycopg driver.
        Non-production: preserves existing DATABASE_URL-first behavior with DB_* fallback.
        Credentials are never logged.
        """
        raw = self.database_url.get_secret_value().strip()
        is_prod = self._is_production_env(self.app_env)
        sslmode = self.db_sslmode.strip()

        if is_prod:
            if not raw:
                raise ValueError(
                    "DATABASE_URL is required when APP_ENV=production. "
                    "Set DATABASE_URL explicitly; DB_* fallback is disabled in production."
                )
            if sslmode != "require":
                raise ValueError("DB_SSLMODE must be 'require' when APP_ENV=production.")

        if raw:
            try:
                url = make_url(raw)
            except Exception as exc:
                raise ValueError(self._redact_database_url_error(exc)) from None
            try:
                driver = self._normalize_database_driver(url.drivername)
            except Exception:
                raise ValueError("Unsupported DATABASE_URL driver.") from None
            if is_prod and driver != "postgresql+psycopg":
                raise ValueError("Production DATABASE_URL must use the 'postgresql+psycopg' driver.")
            url = url.set(drivername=driver)
            if not url.host or not url.database:
                raise ValueError("DATABASE_URL must include host and database name.")

            # Preserve existing query params; enforce/normalize SSL mode when configured.
            existing_sslmode = (url.query.get("sslmode") or "").strip()
            if sslmode:
                if is_prod and sslmode != "require":
                    raise ValueError("DB_SSLMODE must be 'require' when APP_ENV=production.")
                if is_prod and existing_sslmode and existing_sslmode.lower() != "require":
                    raise ValueError("Production DATABASE_URL must not disable SSL (sslmode=require).")
                url = url.update_query_dict({"sslmode": sslmode})
            elif is_prod:
                # Defensive: production requires explicit DB_SSLMODE=require above.
                raise ValueError("DB_SSLMODE must be 'require' when APP_ENV=production.")

            final_sslmode = (url.query.get("sslmode") or "").strip().lower()
            if is_prod and final_sslmode != "require":
                raise ValueError("Production DATABASE_URL must include sslmode=require.")
            return url

        if is_prod:
            # Defensive guard; production must not use DB_* fallback/default localhost values.
            raise ValueError("DATABASE_URL is required when APP_ENV=production.")

        url = URL.create(
            drivername="postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value() or None,
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )
        if sslmode:
            url = url.update_query_dict({"sslmode": sslmode})
        return url


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings instance."""
    return Settings()
