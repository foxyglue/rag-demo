import asyncio
import json
import os
from collections.abc import AsyncGenerator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from firestore_double import DoubleRepository, FirestoreDouble
from test_core_rag import (
    AUTH,
    BOB,
    FINGERPRINT,
    SESSIONS,
    decode_events,
    point,
    post_asgi,
    verified,
)

from backend.chat_store import HISTORY_LIMIT, Attempt, ChatPersistence, ChatStore
from backend.firestore_chat import FirestoreChatStore
from backend.main import create_app
from backend.memory import MockRewriter, estimate, history_window
from backend.rag import ABSTAIN, CLARIFY, SYSTEM, Completion, MockGenerator, Rag, build_context
from shared.config import Settings
from shared.documents import Documents
from shared.index import MockEncoder, SQLiteIndex
from shared.lifecycle import (
    FirestoreRepository,
    Problem,
    SQLiteRepository,
    State,
    metadata_repository,
)
from shared.storage import FileStorage

TOPIC_QUESTION = "Apa informasi tentang Museum Aruna?"
FOLLOW_UP = "Kapan tutupnya?"
RESOLVED = "Kapan Museum Aruna tutup?"
FACT = "Museum Aruna tutup pukul 17:00."


class RewriterSpy:
    def __init__(self, behavior: str = "valid"):
        self.behavior = behavior
        self.calls: list[tuple[str, str]] = []

    async def rewrite(self, question: str, topic: str) -> object:
        self.calls.append((question, topic))
        if self.behavior == "timeout":
            await asyncio.sleep(10)
        if self.behavior == "exception":
            raise RuntimeError("PRIVATE_PROVIDER_PAYLOAD")
        if self.behavior != "valid":
            return {"invalid": "Kapan Museum Bima tutup?", "blank": "", "oversized": "x" * 2000}[
                self.behavior
            ]
        return await MockRewriter().rewrite(question, topic)


class PromptSpy(MockGenerator):
    def __init__(self) -> None:
        self.prompts: list[State] = []

    async def stream(
        self, system: str, prompt: str, output_limit: int
    ) -> AsyncGenerator[str | Completion, None]:
        self.prompts.append(json.loads(prompt))
        async for value in super().stream(system, prompt, output_limit):
            yield value


@dataclass
class Runtime:
    settings: Settings
    repo: SQLiteRepository | FirestoreRepository

    @property
    def root(self) -> Path:
        return self.settings.runtime_dir

    def store(self) -> ChatPersistence:
        if isinstance(self.repo, FirestoreRepository):
            return FirestoreChatStore(self.repo, self.settings, FINGERPRINT)
        return ChatStore(self.repo, self.settings, FINGERPRINT)

    def app(
        self, generator: MockGenerator | None = None, rewrite: RewriterSpy | None = None
    ) -> FastAPI:
        docs = Documents(self.repo, FileStorage(self.root / "objects"), FINGERPRINT)
        if generator is None and rewrite is None:
            return create_app(docs, verified)
        return create_app(
            docs,
            verified,
            Rag(
                self.store(),
                SQLiteIndex(self.root / "index-mock.sqlite"),
                self.settings,
                generator=generator,
                rewriter=rewrite,
            ),
        )

    def add(
        self, doc: str = "museum", version: str = "v1", text: str = FACT, uid: str = "alice"
    ) -> None:
        def activate(state: State) -> None:
            state["documents"][doc] = {"lifecycle_state": "ACTIVE", "active_version_id": version}
            state["versions"][version] = dict(
                document_id=doc,
                state="READY",
                extension=".pdf",
                pipeline_fingerprint=FINGERPRINT,
                original_name="museum.pdf",
            )

        self.repo.mutate(uid, activate)
        index = SQLiteIndex(self.root / "index-mock.sqlite")
        index.upsert([point(f"{uid}:{doc}:{version}", doc, version, uid=uid, raw=text)])

    def restart(self) -> "Runtime":
        if isinstance(self.repo, DoubleRepository):
            return Runtime(self.settings, DoubleRepository(self.repo.double))
        assert isinstance(self.repo, SQLiteRepository)
        return Runtime(self.settings, SQLiteRepository(self.repo.path))


@pytest.fixture(params=["sqlite", "double"])
def runtime(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Runtime:
    monkeypatch.setenv("RUNTIME_DIR", str(tmp_path))
    settings = Settings(runtime_dir=tmp_path, _env_file=None)  # type: ignore[call-arg]
    repo = (
        SQLiteRepository(tmp_path / "metadata.sqlite")
        if request.param == "sqlite"
        else DoubleRepository(FirestoreDouble())
    )
    return Runtime(settings, repo)


def ask(client: TestClient, url: str, request_id: str, content: str) -> list[tuple[str, State]]:
    response = client.post(
        url, headers=AUTH, json=dict(client_request_id=request_id, content=content)
    )
    assert response.status_code == 200
    return decode_events(response.text)


def start(client: TestClient, *, headers: dict[str, str] = AUTH) -> str:
    return f"{SESSIONS}/{client.post(SESSIONS, headers=headers, json={}).json()['id']}/messages"


def test_conditional_rewrite_replay_isolation_and_pagination(
    runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime.add()
    runtime.add("other", "v2", "Museum Bima tutup pukul 23:00.", uid="bob")
    generator, rewrite = PromptSpy(), RewriterSpy()
    encoded = []
    original_encode = MockEncoder.encode

    def encode(provider: MockEncoder, query: str) -> tuple[list[float], State]:
        encoded.append(query)
        return original_encode(provider, query)

    monkeypatch.setattr(MockEncoder, "encode", encode)
    with TestClient(runtime.app(generator, rewrite)) as client:
        url = start(client)
        first = ask(client, url, "topic", TOPIC_QUESTION)
        assert first[-1][0] == "done" and first[-2][1]["items"]
        assert rewrite.calls == []
        follow = ask(client, url, "follow", FOLLOW_UP)
        assert follow[1] == ("delta", {"text": FACT})
        assert follow[-2][1]["items"][0]["version_id"] == "v1"
        assert rewrite.calls == [("kapan tutupnya", "Museum Aruna")]
        assert encoded == [TOPIC_QUESTION, RESOLVED]
        assert generator.prompts[-1]["question"] == FOLLOW_UP
        assert generator.prompts[-1]["resolved_question"] == RESOLVED
        assert generator.prompts[-1]["history"] == [
            {"user": TOPIC_QUESTION, "assistant": FACT + " [S1]"}
        ]
        assert ask(client, url, "chain", "Jam berapa tutupnya?")[1][1]["text"] == FACT
        assert client.get(url, headers=BOB).status_code == 404
        page = client.get(url, headers=AUTH, params={"limit": 3}).json()
        assert [item["sequence"] for item in page["items"]] == [1, 2, 3]
        tail = client.get(url, headers=AUTH, params={"cursor": page["next_cursor"]}).json()
        assert [item["sequence"] for item in tail["items"]] == [4, 5, 6]
        other = start(client)
        assert ask(client, other, "isolated", FOLLOW_UP)[1][1]["text"] == CLARIFY
        assert client.get(SESSIONS, headers=BOB).json()["items"] == []
        sessions = client.get(SESSIONS, headers=AUTH, params={"limit": 1}).json()
        assert sessions["next_cursor"] == sessions["items"][0]["id"]
        assert (
            len(
                client.get(
                    SESSIONS, headers=AUTH, params={"cursor": sessions["next_cursor"]}
                ).json()["items"]
            )
            == 1
        )

    with TestClient(runtime.restart().app(generator, rewrite)) as client:
        replay = client.post(
            url, headers=AUTH, json=dict(client_request_id="follow", content=FOLLOW_UP)
        )
        assert replay.json()["citations"] == follow[-2][1]["items"]
        assert len(rewrite.calls) == 2 and len(generator.prompts) == len(encoded) == 3
        assert client.delete(url.removesuffix("/messages"), headers=AUTH).status_code == 204
        assert client.get(url, headers=AUTH).status_code == 404
        assert ask(client, other, "follow", TOPIC_QUESTION)[-1][0] == "done"


def test_citations_frame_follows_durable_commit(runtime: Runtime) -> None:
    runtime.add(text="Jakarta adalah contoh.")
    store = runtime.store()
    session = store.create("alice", "Commit order", None)["id"]
    checked = []

    def on_frame(frame: str) -> None:
        name, body = decode_events(frame)[0]
        if name == "citations":
            message = runtime.restart().store().messages("alice", session, 0, 20)["items"][-1]
            assert message["status"] == "complete"
            assert message["content"] == "Jakarta adalah contoh. [S1]"
            assert message["citations"] == body["items"]
            checked.append(message["id"])

    asyncio.run(post_asgi(runtime.app(), session, on_frame))
    assert len(checked) == 1


@pytest.mark.parametrize(
    "behavior", ["invalid", "blank", "oversized", "timeout", "exception", "ambiguous"]
)
def test_unresolved_followups_clarify_without_evidence(runtime: Runtime, behavior: str) -> None:
    runtime.add()
    generator, rewrite = PromptSpy(), RewriterSpy(behavior)
    runtime.settings.rewrite_timeout_seconds = 0.01
    with TestClient(runtime.app(generator, rewrite)) as client:
        url = start(client)
        question = (
            "Apa informasi tentang Museum Aruna atau Museum Bima?"
            if behavior == "ambiguous"
            else TOPIC_QUESTION
        )
        ask(client, url, "topic", question)
        events = ask(client, url, "follow", FOLLOW_UP)
        assert events[1:3] == [("delta", {"text": CLARIFY}), ("citations", {"items": []})]
        assert events[-1][0] == "done" and len(generator.prompts) == 1
        assert len(rewrite.calls) == (0 if behavior == "ambiguous" else 1)


def test_history_budget_and_evidence_priority() -> None:
    recent = [("q2", 'é"\\\n'), ("q1", "a1")]
    newest = [{"user": recent[0][0], "assistant": recent[0][1]}]
    exact = estimate(json.dumps(newest, ensure_ascii=False))
    assert history_window(recent, exact) == newest
    assert history_window(recent, exact - 1) == []
    assert history_window([("big", "é" * 900), *recent], 1536) == []
    original = 'Actual question "unchanged"'
    ranked = [dict(point("a", "a", "v", raw=FACT)["payload"], chunk_id="a", file_name="v.pdf")]
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    normal = build_context(original, ranked, settings, 8192, 1024, 5, history=recent)
    data = json.loads(normal.prompt)
    assert [turn["user"] for turn in data["history"]] == ["q1", "q2"]
    evidence_only = build_context(original, ranked, settings, 8192, 1024, 5)
    limit = estimate(evidence_only.prompt) + estimate(SYSTEM) + 64 + 1024
    tight = build_context(original, ranked, settings, limit, 1024, 5, history=recent)
    assert tight == evidence_only and json.loads(tight.prompt)["question"] == original


def admitted(
    store: ChatPersistence, session: str, req: str, question: str, retry: str | None = None
) -> Attempt:
    attempt = store.begin("alice", session, req, question, retry)
    assert isinstance(attempt, Attempt)
    return attempt


class Clock:
    def __init__(self, monkeypatch: pytest.MonkeyPatch):
        self.now = 1_800_000_000.0
        monkeypatch.setattr("backend.chat_store.time", self)
        monkeypatch.setattr("backend.firestore_chat.time", self)

    def time(self) -> float:
        return self.now


def test_history_read_is_bounded_and_retry_preserves_original(
    runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock(monkeypatch)
    store = runtime.store()
    session = store.create("alice", "History", None)["id"]
    for i in range(HISTORY_LIMIT + 2):
        attempt = admitted(store, session, f"many-{i}", f"question {i}")
        store.finish(attempt, {}, f"answer {i}", [], None)
        clock.now += 86400
    failed = admitted(store, session, "failed", TOPIC_QUESTION)
    store.fail(failed, interrupted=False, code="TEST")
    expired = admitted(store, session, "expired", "Interrupted question")
    clock.now += 61
    retry = admitted(store, session, "retry", TOPIC_QUESTION, failed.message_id)
    store.finish(retry, {}, "retried answer", [], None)
    pending = admitted(store, session, "pending", FOLLOW_UP)
    history = store.recent_turns(pending)
    assert len(history) == HISTORY_LIMIT
    assert history[:2] == [(TOPIC_QUESTION, "retried answer"), ("question 65", "answer 65")]
    messages = (
        store.messages("alice", session, 0, 100)["items"]
        + store.messages("alice", session, 100, 100)["items"]
    )
    assert sum(item["content"] == TOPIC_QUESTION for item in messages) == 1
    assert (
        next(item for item in messages if item["id"] == expired.message_id)["status"]
        == "interrupted"
    )


@pytest.mark.parametrize("change", ["delete", "replace"])
def test_stream_commit_rejects_changed_evidence(runtime: Runtime, change: str) -> None:
    runtime.add()
    with TestClient(runtime.app()) as client:
        url = start(client)
        ask(client, url, "topic", TOPIC_QUESTION)

    class Revoked(MockGenerator):
        async def stream(
            self, system: str, prompt: str, output_limit: int
        ) -> AsyncGenerator[str | Completion, None]:
            yield FACT + " [S1]"
            if change == "delete":
                runtime.repo.mutate("alice", lambda state: state["documents"].pop("museum"))
            else:
                runtime.add(version="v2", text="Museum Aruna tutup pukul 19:00.")
            yield Completion(("S1",))

    with TestClient(runtime.app(Revoked())) as client:
        events = ask(client, url, "revoked", FOLLOW_UP)
        assert [event for event, _ in events] == ["start", "delta", "error"]
        assert events[-1][1]["code"] == "EVIDENCE_CHANGED"
        replay = client.post(
            url, headers=AUTH, json=dict(client_request_id="revoked", content=FOLLOW_UP)
        )
        assert replay.json()["citations"] == [] and replay.json()["content"] is None
    with TestClient(runtime.app()) as client:
        fresh = ask(client, url, "after", FOLLOW_UP)
        if change == "replace":
            assert fresh[1][1]["text"] == "Museum Aruna tutup pukul 19:00."
            assert fresh[-2][1]["items"][0]["version_id"] == "v2"
        else:
            assert fresh[1][1]["text"] == ABSTAIN and fresh[-2][1]["items"] == []
    if isinstance(runtime.repo, DoubleRepository):
        grounded_commits = [
            reads
            for reads, writes in runtime.repo.double.commits
            if any(
                record.get("completed_sequence") and record.get("citations")
                for record in writes.values()
            )
        ]
        assert grounded_commits
        for reads in grounded_commits:
            assert any(path.startswith("ingestion_workspaces/") for path in reads)
            assert any(path.endswith("/sessions/" + url.split("/")[-2]) for path in reads)


def test_restart_expiry_fencing_and_atomic_quota(
    runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Clock(monkeypatch)
    runtime.settings.max_chat_requests_per_user_day = (
        runtime.settings.max_chat_requests_shared_minute
    ) = 2
    first, second = runtime.store(), runtime.restart().store()
    session = first.create("alice", "Race", None)["id"]
    other = first.create("alice", "Other", None)["id"]
    bob = first.create("bob", "Bob", None)["id"]
    bob_other = first.create("bob", "Bob other", None)["id"]
    gate = Barrier(2, timeout=3)

    def race(store: ChatPersistence, req: str) -> Attempt | str:
        gate.wait()
        try:
            return admitted(store, session, req, TOPIC_QUESTION)
        except Problem as error:
            return error.code

    with ThreadPoolExecutor(max_workers=2) as pool:
        left = pool.submit(race, first, "left")
        right = pool.submit(race, second, "right")
        results = [left.result(), right.result()]
    stale = next(result for result in results if isinstance(result, Attempt))
    assert "GENERATION_ACTIVE" in results
    with pytest.raises(Problem, match="IDEMPOTENCY_CONFLICT"):
        second.begin("alice", other, stale.request_id, TOPIC_QUESTION, None)
    clock.now += 61
    new = admitted(second, session, "retry", TOPIC_QUESTION, stale.message_id)
    first.fail(stale, interrupted=False, code="STALE_WRITER")
    with pytest.raises(Problem, match="GENERATION_INTERRUPTED"):
        first.finish(stale, {}, ABSTAIN, [], None)
    second.finish(new, {}, ABSTAIN, [], None)
    assert (
        second.messages("alice", session, 0, 20)["items"][1]["error_code"]
        == "GENERATION_INTERRUPTED"
    )
    with pytest.raises(Problem, match="CHAT_QUOTA"):
        second.begin("alice", other, "third", TOPIC_QUESTION, None)
    allowed = second.begin("bob", bob, stale.request_id, TOPIC_QUESTION, None)
    assert isinstance(allowed, Attempt)
    with pytest.raises(Problem, match="CHAT_QUOTA"):
        second.begin("bob", bob_other, "over-shared", TOPIC_QUESTION, None)


@pytest.mark.parametrize("host", [None, "firestore.googleapis.com:443", "127.0.0.1:0"])
def test_emulator_requires_explicit_loopback(
    monkeypatch: pytest.MonkeyPatch, host: str | None
) -> None:
    if host is None:
        monkeypatch.delenv("FIRESTORE_EMULATOR_HOST", raising=False)
    else:
        monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", host)
    settings = Settings(metadata_provider="firestore_emulator", _env_file=None)  # type: ignore[call-arg]
    with pytest.raises(RuntimeError, match="loopback"):
        metadata_repository(settings)


def test_app_rejects_split_chat_metadata(runtime: Runtime) -> None:
    other = SQLiteRepository(runtime.root / "other.sqlite")
    docs = Documents(other, FileStorage(runtime.root / "other"), FINGERPRINT)
    rag = Rag(runtime.store(), SQLiteIndex(runtime.root / "index-mock.sqlite"), runtime.settings)
    with pytest.raises(ValueError, match="authoritative repository"):
        create_app(docs, verified, rag)


@pytest.mark.skipif(
    os.environ.get("RUN_FIRESTORE_EMULATOR_TESTS") != "1", reason="local emulator opt-in"
)
def test_firestore_emulator_sdk_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from google.cloud import firestore

    settings = Settings(
        metadata_provider="firestore_emulator", runtime_dir=tmp_path, _env_file=None
    )  # type: ignore[call-arg]
    monkeypatch.setenv("RUNTIME_DIR", str(tmp_path))
    assert isinstance(metadata_repository(settings), FirestoreRepository)
    project = f"demo-rag-{uuid4().hex[:12]}"

    def open_client() -> Runtime:
        client = firestore.Client(project=project)
        return Runtime(settings, FirestoreRepository(client))

    runtime = open_client()
    runtime.add()
    with TestClient(runtime.app()) as client:
        url = start(client)
        assert ask(client, url, "topic", TOPIC_QUESTION)[-1][0] == "done"
    restarted = open_client()
    with TestClient(restarted.app()) as client:
        follow = ask(client, url, "follow", FOLLOW_UP)
        assert follow[1][1]["text"] == FACT
        replay = client.post(
            url, headers=AUTH, json=dict(client_request_id="follow", content=FOLLOW_UP)
        )
        assert replay.json()["citations"] == follow[-2][1]["items"]

        clock = Clock(monkeypatch)
        session = url.split("/")[-2]
        stale = admitted(runtime.store(), session, "expired", TOPIC_QUESTION)
        clock.now += 61
        recovered = admitted(restarted.store(), session, "retry", TOPIC_QUESTION, stale.message_id)
        with pytest.raises(Problem, match="GENERATION_INTERRUPTED"):
            runtime.store().finish(stale, {}, ABSTAIN, [], None)
        restarted.store().finish(recovered, {}, ABSTAIN, [], None)
        items = client.get(url, headers=AUTH).json()["items"]
        assert items[-1]["user_message_id"] == items[-3]["id"]
        assert items[-2]["status"] == "interrupted"
        assert client.delete(url.removesuffix("/messages"), headers=AUTH).status_code == 204
        assert client.get(url, headers=AUTH).status_code == 404
