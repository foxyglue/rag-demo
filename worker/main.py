import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from shared.config import load_settings
from worker.ingestion import LocalQueue
from worker.run import build_worker, scan


def create_app() -> FastAPI:
    settings = load_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        worker, hints = build_worker(), LocalQueue()
        stop = asyncio.Event()

        async def dispatch() -> None:
            while not stop.is_set():
                try:
                    await asyncio.to_thread(scan, worker, hints)
                except Exception:
                    pass  # Durable jobs are rediscovered; never log raw SDK/document exceptions.
                try:
                    await asyncio.wait_for(stop.wait(), timeout=2)
                except TimeoutError:
                    pass

        task = asyncio.create_task(dispatch())
        try:
            yield
        finally:
            stop.set()
            await task

    app = FastAPI(
        title="rag-demo worker", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "worker", "mode": settings.ai_provider_mode}

    return app
