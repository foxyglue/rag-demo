from fastapi import FastAPI

from shared.config import load_settings


def create_app() -> FastAPI:
    settings = load_settings()
    app = FastAPI(title="rag-demo worker", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "worker", "mode": settings.ai_provider_mode}

    return app
