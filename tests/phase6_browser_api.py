"""Loopback-only Playwright fixture. The runtime application never imports this module."""

import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import aclosing, asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi import FastAPI
from starlette.concurrency import run_in_threadpool
from test_core_rag import FINGERPRINT, Local
from test_lifecycle import SyntheticParser

from backend.chat_store import ChatStore
from backend.rag import Completion, MockGenerator
from shared.config import Settings
from shared.documents import Documents
from shared.index import MockEncoder, SQLiteIndex
from shared.lifecycle import SQLiteRepository, State
from shared.storage import FileStorage
from shared.uploads import validate_file
from worker.ingestion import Ingestion


class BrowserParser(SyntheticParser):
    def parse(self, data: bytes, version: State) -> State:
        parsed = super().parse(data, version)
        if version["page_count"]:
            parsed["chunks"][0]["page_numbers"] = [1]
        return parsed


class GatedGenerator(MockGenerator):
    def __init__(self) -> None:
        self.gates = {marker: asyncio.Event() for marker in ("bertahap", "putus")}

    async def stream(
        self, system: str, prompt: str, output_limit: int
    ) -> AsyncGenerator[str | Completion, None]:
        question = json.loads(prompt)["question"]
        gate = next((gate for marker, gate in self.gates.items() if marker in question), None)
        async with aclosing(super().stream(system, prompt, output_limit)) as items:
            async for item in items:
                yield item
                if gate is not None:
                    await gate.wait()
                    gate = None


def create() -> FastAPI:
    cache = Path(".cache")
    cache.mkdir(exist_ok=True)
    directory = TemporaryDirectory(prefix="phase6-browser-", dir=cache)
    runtime = Path(directory.name)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    repo = SQLiteRepository(runtime / "state.sqlite")
    index = SQLiteIndex(runtime / "index.sqlite")
    docs = Documents(repo, FileStorage(runtime / "objects"), FINGERPRINT, validate_file)
    worker = Ingestion(docs, BrowserParser(), MockEncoder(), index)
    system = Local(docs, ChatStore(repo, settings, FINGERPRINT), index, worker, settings)
    generator = GatedGenerator()
    app = system.app(generator)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
        try:
            yield
        finally:
            directory.cleanup()

    app.router.lifespan_context = lifespan

    @app.post("/__phase6/jobs/{job_id}")
    async def finish_job(job_id: str) -> dict[str, bool]:
        return {"processed": await run_in_threadpool(worker.process, "alice", job_id)}

    @app.post("/__phase6/stream/{marker}")
    async def unlock_stream(marker: str) -> None:
        generator.gates[marker].set()

    return app
