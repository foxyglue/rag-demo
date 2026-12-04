from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.main import create_app as create_api
from shared.config import Settings
from worker.main import create_app as create_worker

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)


@pytest.mark.parametrize("factory,service", [(create_api, "api"), (create_worker, "worker")])
def test_health_and_authenticated_document_boundary(
    factory: Callable[[], FastAPI], service: str
) -> None:
    with TestClient(factory()) as client:
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "service": service, "mode": "mock"}
        assert client.get("/api/v1/documents").status_code == (401 if service == "api" else 404)
        assert client.post("/internal/jobs/run", json={}).status_code == 404


def test_environment_template_is_safe() -> None:
    settings = Settings(_env_file=ROOT / ".env.example")  # type: ignore[call-arg]
    assert settings.ai_provider_mode == "mock"
    assert settings.allow_paid_models is False
    assert settings.llm_fallback_enabled is False


@pytest.mark.parametrize("factory", [create_api, create_worker])
@pytest.mark.parametrize(
    "name,value",
    [
        ("APP_ENV", "production"),
        ("AI_PROVIDER_MODE", "real"),
        ("ALLOW_PAID_MODELS", "true"),
        ("LLM_FALLBACK_ENABLED", "true"),
        ("QUEUE_PROVIDER", "cloud_tasks"),
        ("ALLOW_PAID_MODELS", "synthetic-secret-never-log"),
    ],
)
def test_unsafe_config_fails_without_echoing_values(
    monkeypatch: pytest.MonkeyPatch, factory: Callable[[], FastAPI], name: str, value: str
) -> None:
    monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError, match="Invalid Phase 1 settings") as error:
        factory()
    assert value not in str(error.value)


def test_environment_overrides_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("AI_PROVIDER_MODE=real\n", encoding="utf-8")
    with pytest.raises(RuntimeError):
        create_api()
    monkeypatch.setenv("AI_PROVIDER_MODE", "mock")
    assert create_api().title == "rag-demo API"
