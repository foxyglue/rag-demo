"""Authenticated session contract and cancellation-safe SSE transport."""

import asyncio
import datetime
from collections.abc import Callable
from contextlib import suppress
from typing import Annotated, TypeAlias

from anyio import CancelScope, create_task_group
from fastapi import APIRouter, Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect
from starlette.types import Receive, Scope, Send

from backend.chat_store import Attempt
from backend.rag import Rag
from shared.lifecycle import Problem, State

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]


class SessionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Title = "Chat baru"
    selected_document_ids: list[Identifier] | None = Field(default=None, max_length=20)


class MessageInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str = Field(min_length=1, max_length=1800)
    client_request_id: str = Field(pattern=r"^[a-zA-Z0-9_.:-]{1,128}$")
    retry_of: Identifier | None = None


async def read_payload[T: BaseModel](request: Request, schema: type[T]) -> T:
    if request.headers.get("content-type", "").partition(";")[0].strip() != "application/json":
        raise Problem("INVALID_REQUEST", 422)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 16 * 1024:
            raise Problem("REQUEST_LIMIT", 413)
        data.extend(chunk)
    try:
        return schema.model_validate_json(data)
    except ValidationError:
        raise Problem("INVALID_REQUEST", 422) from None


def json_body(schema: type[BaseModel]) -> State:
    return {
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": schema.model_json_schema()}},
        }
    }


def public_record(record: State) -> State:
    return {
        key: datetime.datetime.fromtimestamp(value, datetime.UTC).isoformat().replace("+00:00", "Z")
        if key.endswith("_at")
        else value
        for key, value in record.items()
    }


class ChatStream(StreamingResponse):
    def __init__(self, rag: Rag, attempt: Attempt):
        self.rag, self.attempt = rag, attempt
        self.events = rag.events(attempt)
        super().__init__(
            self.events,
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-store",
                "X-Accel-Buffering": "no",
            },
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async with create_task_group() as tasks:

            async def watch() -> None:
                await self.listen_for_disconnect(receive)
                tasks.cancel_scope.cancel()

            tasks.start_soon(watch)
            try:
                async with asyncio.timeout(self.rag.settings.generation_timeout_seconds + 10):
                    await self.stream_response(send)
            except (OSError, TimeoutError, ClientDisconnect):
                pass
            finally:
                tasks.cancel_scope.cancel()
                with CancelScope(shield=True):
                    try:
                        with suppress(Exception):
                            await self.events.aclose()
                    finally:
                        try:
                            await run_in_threadpool(
                                self.rag.store.fail,
                                self.attempt,
                                interrupted=True,
                                code="GENERATION_INTERRUPTED",
                            )
                        except Exception:
                            pass  # The persisted lease expires if cleanup cannot write.


def register_chat(app: FastAPI, user: Callable[..., str], rag: Rag) -> None:
    router = APIRouter(prefix="/api/v1/sessions")
    User: TypeAlias = Annotated[str, Depends(user)]  # noqa: UP040 - FastAPI evaluates metadata
    store = rag.store

    @router.post("", status_code=201, openapi_extra=json_body(SessionInput))
    async def create(request: Request, uid: User) -> Response:
        body = await read_payload(request, SessionInput)
        record = await run_in_threadpool(store.create, uid, body.title, body.selected_document_ids)
        return JSONResponse(
            public_record(record), status_code=201, headers={"Cache-Control": "no-store"}
        )

    @router.get("")
    def list_sessions(
        uid: User, limit: int = Query(20, ge=1, le=100), cursor: Identifier | None = None
    ) -> Response:
        result = store.list_sessions(uid, cursor or "", limit)
        result["items"] = [public_record(item) for item in result["items"]]
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @router.patch("/{session_id}", openapi_extra=json_body(SessionInput))
    async def patch(session_id: Identifier, request: Request, uid: User) -> Response:
        body = await read_payload(request, SessionInput)
        changes = body.model_dump(exclude_unset=True)
        record = await run_in_threadpool(store.patch, uid, session_id, changes)
        return JSONResponse(public_record(record), headers={"Cache-Control": "no-store"})

    @router.delete("/{session_id}", status_code=204)
    def delete(session_id: Identifier, uid: User) -> Response:
        store.delete(uid, session_id)
        return Response(status_code=204)

    @router.get("/{session_id}/messages")
    def messages(
        session_id: Identifier,
        uid: User,
        limit: int = Query(20, ge=1, le=100),
        cursor: str = Query("", pattern=r"^[0-9]{0,19}$"),
    ) -> Response:
        after = int(cursor or "0")
        if after > 2**63 - 1:
            raise Problem("INVALID_CURSOR", 422)
        result = store.messages(uid, session_id, after, limit)
        result["items"] = [public_record(item) for item in result["items"]]
        return JSONResponse(result, headers={"Cache-Control": "no-store"})

    @router.post(
        "/{session_id}/messages",
        openapi_extra=json_body(MessageInput),
        responses={200: {"content": {"text/event-stream": {}}}},
    )
    async def ask(session_id: Identifier, request: Request, uid: User) -> Response:
        body = await read_payload(request, MessageInput)
        rag.validate_query(body.content)
        # Keep synchronous storage calls off the event loop.
        # jalanin function store.begin di threadpool, karena ini bisa blocking
        result = await run_in_threadpool(
            store.begin, uid, session_id, body.client_request_id, body.content, body.retry_of
        )
        if isinstance(result, Attempt):
            return ChatStream(rag, result)
        return JSONResponse(public_record(result), headers={"Cache-Control": "no-store"})

    app.include_router(router)
