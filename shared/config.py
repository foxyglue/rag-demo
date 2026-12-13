from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    app_env: Literal["local"] = "local"
    ai_provider_mode: Literal["mock"] = "mock"
    allow_paid_models: bool = False
    llm_fallback_enabled: bool = False
    queue_provider: Literal["local"] = "local"
    metadata_provider: Literal["sqlite", "firestore_emulator"] = "sqlite"
    runtime_dir: Path = Path("data")
    firebase_project_id: str = ""
    max_file_mb: int = Field(default=20, ge=1, le=20)
    max_pages: int = Field(default=50, ge=1, le=50)
    max_chunks: int = Field(default=2000, ge=1, le=2000)
    max_documents_per_user: int = Field(default=20, ge=1, le=20)
    max_storage_mb_per_user: int = Field(default=100, ge=1, le=100)
    max_active_jobs_per_user: int = Field(default=2, ge=1, le=2)
    max_job_retries: int = Field(default=3, ge=0, le=3)
    dense_top_k: int = Field(default=20, ge=1, le=20)
    sparse_top_k: int = Field(default=20, ge=1, le=20)
    candidate_top_k: int = Field(default=20, ge=1, le=20)
    final_top_k: int = Field(default=5, ge=1, le=5)
    rerank_mode: Literal["off", "always"] = "off"
    max_document_context_tokens: int = Field(default=4096, ge=1, le=4096)
    max_total_context_tokens: int = Field(default=8192, ge=1, le=8192)
    max_output_tokens: int = Field(default=1024, ge=1, le=1024)
    memory_target_tokens: int = Field(default=1536, ge=1, le=1536)
    max_chat_requests_per_user_day: int = Field(default=20, ge=1, le=20)
    max_chat_requests_shared_minute: int = Field(default=60, ge=1, le=60)
    generation_timeout_seconds: float = Field(default=30, gt=0, le=30)
    rerank_timeout_seconds: float = Field(default=2, gt=0, le=2)
    rewrite_timeout_seconds: float = Field(default=1, gt=0, le=2)

    @model_validator(mode="after")
    def require_mock_only(self) -> "Settings":
        if self.allow_paid_models or self.llm_fallback_enabled:
            raise ValueError("Paid models and provider fallback are disabled")
        if self.max_total_context_tokens <= self.max_output_tokens:
            raise ValueError("Total context must exceed the output reserve")
        return self


def load_settings() -> Settings:
    try:
        return Settings()
    except ValidationError:
        raise RuntimeError(
            "Invalid settings. Use local environment/queue, mock AI, "
            "ALLOW_PAID_MODELS=false and LLM_FALLBACK_ENABLED=false."
        ) from None
