"""Authoritative metadata transactions. External IO stays outside these callbacks."""

import hashlib
import json
import os
import re
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol, TypeVar

from shared.config import Settings

State = dict[str, Any]
T = TypeVar("T")


class Problem(Exception):
    def __init__(self, code: str, status: int = 409, retryable: bool = False):
        self.code, self.status, self.retryable = code, status, retryable
        super().__init__(code)


def owner_key(uid: str) -> str:
    return hashlib.sha256(uid.encode()).hexdigest()


def empty_state() -> State:
    return {"documents": {}, "versions": {}, "jobs": {}, "requests": {}}


class Repository(Protocol):
    def mutate(self, uid: str, change: Callable[[State], T]) -> T: ...
    def owners(self) -> list[str]: ...


class SQLiteRepository:
    """Local single-host durable state; each call opens its own transaction."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("CREATE TABLE IF NOT EXISTS workspaces (uid TEXT PRIMARY KEY, body TEXT)")

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=30)

    @staticmethod
    def read_workspace(db: sqlite3.Connection, uid: str) -> State:
        row = db.execute("SELECT body FROM workspaces WHERE uid=?", (uid,)).fetchone()
        state: State = json.loads(row[0]) if row else empty_state()
        return state

    def mutate(self, uid: str, change: Callable[[State], T]) -> T:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            state = self.read_workspace(db, uid)
            before = json.dumps(state, ensure_ascii=True)
            result = change(state)
            body = json.dumps(state, ensure_ascii=True)
            if len(body.encode()) > 800_000:
                raise Problem("METADATA_LIMIT", 429)
            if body != before:
                db.execute("INSERT OR REPLACE INTO workspaces VALUES (?,?)", (uid, body))
            return result

    def owners(self) -> list[str]:
        with self.connect() as db:
            return [row[0] for row in db.execute("SELECT uid FROM workspaces")]


class FirestoreRepository:
    """One bounded metadata aggregate per workspace; no chunks or original text here."""

    def __init__(self, client: Any):
        self.client = client

    def transaction(self, change: Callable[[Any], T]) -> T:
        from google.cloud import firestore

        result: T = firestore.transactional(change)(self.client.transaction())
        return result

    def workspace(self, uid: str) -> Any:
        return self.client.collection("ingestion_workspaces").document(owner_key(uid))

    def read_workspace(self, transaction: Any, uid: str) -> State:
        record = self.workspace(uid).get(transaction=transaction, timeout=3).to_dict()
        state: State = json.loads(record["body"]) if record else empty_state()
        return state

    def mutate(self, uid: str, change: Callable[[State], T]) -> T:
        def apply(transaction: Any) -> T:
            state = self.read_workspace(transaction, uid)
            before = json.dumps(state, ensure_ascii=True)
            result = change(state)
            body = json.dumps(state, ensure_ascii=True)
            if len(body.encode()) > 800_000:
                raise Problem("METADATA_LIMIT", 429)
            if body != before:
                transaction.set(self.workspace(uid), {"uid": uid, "body": body})
            return result

        return self.transaction(apply)

    def owners(self) -> list[str]:
        return [
            doc.to_dict()["uid"] for doc in self.client.collection("ingestion_workspaces").stream()
        ]


def metadata_repository(settings: Settings) -> SQLiteRepository | FirestoreRepository:
    if settings.metadata_provider == "sqlite":
        return SQLiteRepository(settings.runtime_dir / "metadata.sqlite")

    host = os.environ.get("FIRESTORE_EMULATOR_HOST", "")
    match = re.fullmatch(r"(?:127\.0\.0\.1|\[::1\]):([0-9]{1,5})", host)
    if match is None or not 1 <= int(match[1]) <= 65535:
        raise RuntimeError(
            "Firestore requires FIRESTORE_EMULATOR_HOST on an explicit loopback port"
        )
    from google.cloud import firestore

    # The SDK uses anonymous credentials when FIRESTORE_EMULATOR_HOST is set.
    return FirestoreRepository(firestore.Client(project="demo-rag"))


def document(state: State, doc_id: str) -> State:
    doc: State | None = state["documents"].get(doc_id)
    if doc is None:
        raise Problem("NOT_FOUND", 404)
    return doc


def job_record(state: State, job_id: str) -> State:
    job: State | None = state["jobs"].get(job_id)
    if job is None:
        raise Problem("NOT_FOUND", 404)
    return job
