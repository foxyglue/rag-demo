import datetime
import re
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, TypeAlias
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from backend.auth import verify_token
from backend.chat_api import register_chat
from backend.chat_store import ChatStore
from backend.firestore_chat import FirestoreChatStore
from backend.rag import Rag
from shared.config import load_settings
from shared.documents import Documents
from shared.index import SQLiteIndex
from shared.lifecycle import FirestoreRepository, Problem, SQLiteRepository, metadata_repository
from shared.pipeline import pipeline_fingerprint
from shared.storage import FileStorage


def create_app(
    documents: Documents | None = None,
    verifier: Callable[[str], str] | None = None,
    rag: Rag | None = None,
) -> FastAPI:
    settings = load_settings()
    app = FastAPI(title="rag-demo API", version="0.1.0")
    if documents is None:
        documents = Documents(
            metadata_repository(settings),
            FileStorage(settings.runtime_dir / "objects"),
            pipeline_fingerprint(),
            settings=settings,
        )
    service = documents

    def public_doc(doc: dict[str, Any]) -> dict[str, Any]:
        return {
            k: datetime.datetime.fromtimestamp(v, datetime.UTC).isoformat().replace("+00:00", "Z")
            if k.endswith("_at") and isinstance(v, (float, int))
            else v
            for k, v in doc.items()
        }

    @app.exception_handler(Problem)
    async def problem_handler(request: Request, error: Problem) -> JSONResponse:
        return JSONResponse(
            status_code=error.status,
            content={
                "error": {
                    "code": error.code,
                    "message": error.code.replace("_", " ").lower(),
                    "retryable": error.retryable,
                    "request_id": uuid4().hex,
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, error: RequestValidationError) -> JSONResponse:
        return await problem_handler(request, Problem("INVALID_REQUEST", 422))

    @app.exception_handler(Exception)
    async def unexpected_handler(request: Request, error: Exception) -> JSONResponse:
        return await problem_handler(request, Problem("SERVICE_UNAVAILABLE", 503, True))

    @app.middleware("http")
    async def safe_errors(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            return await call_next(request)
        except Exception:
            return await problem_handler(request, Problem("SERVICE_UNAVAILABLE", 503, True))

    def user(authorization: Annotated[str | None, Header()] = None) -> str:
        if not authorization or not authorization.startswith("Bearer "):
            raise Problem("AUTH_REQUIRED", 401)
        token = authorization[7:]
        return verifier(token) if verifier else verify_token(token, settings.firebase_project_id)

    User: TypeAlias = Annotated[str, Depends(user)]  # noqa: UP040 - evaluated FastAPI metadata
    Key: TypeAlias = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]  # noqa: UP040

    if rag is None:
        if isinstance(service.repo, SQLiteRepository):
            rag = Rag(
                ChatStore(service.repo, settings, service.fingerprint),
                SQLiteIndex(service.repo.path.parent / "index-mock.sqlite"),
                settings,
            )
        elif isinstance(service.repo, FirestoreRepository):
            rag = Rag(
                FirestoreChatStore(service.repo, settings, service.fingerprint),
                SQLiteIndex(settings.runtime_dir / "index-mock.sqlite"),
                settings,
            )
    if rag is not None:
        if rag.store.repo is not service.repo:
            raise ValueError("Chat and document metadata must share the authoritative repository")
        register_chat(app, user, rag)

    async def upload(request: Request, uid: str, key: str, doc_id: str | None) -> dict[str, Any]:
        size = 0
        # Bound the whole multipart request before invoking its parser, including chunked transfers.
        body = bytearray()
        async for piece in request.stream():
            size += len(piece)
            if size > 21 * 1024**2:
                raise Problem("FILE_LIMIT", 413)
            body.extend(piece)

        async def bounded_body() -> Any:
            yield bytes(body)

        parser = MultiPartParser(
            request.headers, bounded_body(), max_files=1, max_fields=1, max_part_size=20 * 1024**2
        )
        parser.spool_max_size = (
            21 * 1024**2
        )  # Bounded body fits RAM; no system-temp document spooling.
        try:
            form = await parser.parse()
        except MultiPartException:
            raise Problem("INVALID_UPLOAD", 422) from None
        try:
            file = form.get("file")
            if not isinstance(file, UploadFile) or set(form) - {"file", "ocr_mode"}:
                raise Problem("INVALID_UPLOAD", 422)
            if len(form.multi_items()) != len(form):
                raise Problem("INVALID_UPLOAD", 422)
            data = bytearray()
            while piece := await file.read(64 * 1024):
                data.extend(piece)
                if len(data) > 20 * 1024**2:
                    raise Problem("FILE_LIMIT", 413)
            ocr = form.get("ocr_mode", "auto")
            if not isinstance(ocr, str):
                raise Problem("INVALID_OCR", 422)
            from starlette.concurrency import run_in_threadpool

            return await run_in_threadpool(
                service.upload,
                uid,
                file.filename or "",
                file.content_type or "",
                bytes(data),
                ocr,
                key,
                doc_id,
            )
        finally:
            await form.close()

    @app.get("/api/v1/documents")
    def list_documents(
        uid: User, cursor: str = "", limit: int = Query(20, ge=1, le=100)
    ) -> dict[str, Any]:
        if cursor and not re.fullmatch("[a-f0-9]{32}", cursor):
            raise Problem("INVALID_CURSOR", 422)
        items = service.repo.mutate(
            uid,
            lambda s: [
                dict(d)
                for identifier, d in sorted(s["documents"].items())
                if identifier > cursor and d["lifecycle_state"] != "DELETED"
            ],
        )
        return {
            "items": [public_doc(doc) for doc in items[:limit]],
            "next_cursor": items[limit - 1]["id"] if len(items) > limit else None,
        }

    @app.post("/api/v1/documents", status_code=202)
    async def add(request: Request, uid: User, key: Key) -> dict[str, Any]:
        return await upload(request, uid, key, None)

    @app.post("/api/v1/documents/{doc_id}/versions", status_code=202)
    async def replace(doc_id: str, request: Request, uid: User, key: Key) -> dict[str, Any]:
        return await upload(request, uid, key, doc_id)

    @app.get("/api/v1/documents/{doc_id}")
    def get_document(doc_id: str, uid: User) -> dict[str, Any]:
        doc = service.get(uid, doc_id)
        versions = service.repo.mutate(
            uid,
            lambda s: [
                {
                    k: v[k]
                    for k in ("id", "state", "error_code", "page_count", "chunk_count", "ocr_mode")
                }
                for v in s["versions"].values()
                if v["document_id"] == doc_id
            ],
        )
        return dict(public_doc(doc), versions=versions)

    class Rename(BaseModel):
        model_config = ConfigDict(extra="forbid")
        display_name: str

    class Reindex(BaseModel):
        model_config = ConfigDict(extra="forbid")
        ocr_mode: str | None = None

    @app.patch("/api/v1/documents/{doc_id}")
    def rename(doc_id: str, body: Rename, uid: User) -> dict[str, Any]:
        return public_doc(service.rename(uid, doc_id, body.display_name))

    @app.post("/api/v1/documents/{doc_id}/reindex", status_code=202)
    def reindex(doc_id: str, uid: User, key: Key, body: Reindex | None = None) -> dict[str, Any]:
        return service.reindex(uid, doc_id, body.ocr_mode if body else None, key)

    @app.delete("/api/v1/documents/{doc_id}", status_code=202)
    def delete(doc_id: str, uid: User, key: Key) -> dict[str, Any]:
        return service.delete(uid, doc_id, key)

    @app.get("/api/v1/documents/{doc_id}/versions/{version_id}/source")
    def source(doc_id: str, version_id: str, uid: User) -> Response:
        data, mime = service.source(uid, doc_id, version_id)
        return Response(
            data,
            media_type=mime,
            headers={
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Content-Disposition": "attachment; filename=source",
            },
        )

    @app.get("/api/v1/jobs/{job_id}")
    def get_job(job_id: str, uid: User) -> dict[str, Any]:
        job = service.job(uid, job_id)
        return {
            k: job[k]
            for k in (
                "id",
                "document_id",
                "version_id",
                "state",
                "attempts",
                "last_error",
                "retryable",
            )
        }

    @app.post("/api/v1/jobs/{job_id}/retry", status_code=202)
    def retry(job_id: str, uid: User, key: Key) -> dict[str, Any]:
        return service.retry(uid, job_id, key)

    @app.get("/healthz")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "api", "mode": settings.ai_provider_mode}

    return app
