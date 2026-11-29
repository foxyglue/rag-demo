from fastapi import FastAPI

from shared.config import load_settings


def create_app() -> FastAPI:
    settings = load_settings()
    app = FastAPI(title="rag-demo API", version="0.1.0")

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "api", "mode": settings.ai_provider_mode}

    return app
