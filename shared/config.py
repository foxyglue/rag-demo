from typing import Literal

from pydantic import ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    app_env: Literal["local"] = "local"
    ai_provider_mode: Literal["mock"] = "mock"
    allow_paid_models: bool = False
    llm_fallback_enabled: bool = False
    queue_provider: Literal["local"] = "local"

    @model_validator(mode="after")
    def require_mock_only(self) -> "Settings":
        if self.allow_paid_models or self.llm_fallback_enabled:
            raise ValueError("Paid models and provider fallback are disabled in Phase 1")
        return self


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError:
        raise RuntimeError(
            "Invalid Phase 1 settings. Use local environment/queue, mock AI, "
            "ALLOW_PAID_MODELS=false and LLM_FALLBACK_ENABLED=false."
        ) from None
