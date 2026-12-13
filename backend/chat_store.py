"""SQLite sessions and fenced attempts on the document metadata database."""

import hashlib
import json
import sqlite3
import time
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Protocol
from uuid import uuid4

from shared.config import Settings
from shared.lifecycle import Problem, Repository, SQLiteRepository, State

HISTORY_LIMIT = 64
LEASE_SECONDS = 60


def request_signature(session_id: str, content: str, retry_of: str | None) -> str:
    return hashlib.sha256(json.dumps([session_id, content, retry_of]).encode()).hexdigest()


def check_selection(workspace: State, selected: list[str]) -> None:
    docs = workspace["documents"]
    if any(doc not in docs or docs[doc]["lifecycle_state"] != "ACTIVE" for doc in selected):
        raise Problem("NOT_FOUND", 404)


def active_versions(
    workspace: State, selected: list[str] | None, fingerprint: str
) -> dict[str, str]:
    active: dict[str, str] = {}
    for doc_id, doc in workspace["documents"].items():
        if doc["lifecycle_state"] != "ACTIVE" or (selected is not None and doc_id not in selected):
            continue
        version_id = doc["active_version_id"]
        version = workspace["versions"].get(version_id)
        if (
            version
            and version["document_id"] == doc_id
            and version["state"] == "READY"
            and version["pipeline_fingerprint"] == fingerprint
        ):
            active[doc_id] = version_id
    return active


@dataclass(frozen=True)
class Attempt:
    uid: str
    session_id: str
    message_id: str
    request_id: str
    content: str
    selected: list[str] | None


def eligible_hits(workspace: State, active: dict[str, str], ranked: list[State]) -> list[State]:
    result = []
    for hit in ranked:
        if active.get(hit["document_id"]) == hit["version_id"]:
            version = workspace["versions"][hit["version_id"]]
            pages = None if version["extension"] == ".docx" else hit["page_numbers"]
            result.append(dict(hit, file_name=version["original_name"], page_numbers=pages))
    return result


def check_evidence(active: dict[str, str], evidence: dict[str, str]) -> None:
    if any(active.get(doc) != version for doc, version in evidence.items()):
        raise Problem("EVIDENCE_CHANGED", 409, True)


class ChatPersistence(Protocol):
    @property
    def repo(self) -> Repository: ...
    @property
    def fingerprint(self) -> str: ...
    def create(self, uid: str, title: str, selected: list[str] | None) -> State: ...
    def list_sessions(self, uid: str, cursor: str, limit: int) -> State: ...
    def patch(self, uid: str, session_id: str, changes: State) -> State: ...
    def delete(self, uid: str, session_id: str) -> None: ...
    def messages(self, uid: str, session_id: str, cursor: int, limit: int) -> State: ...
    def begin(
        self, uid: str, session_id: str, request_id: str, content: str, retry_of: str | None
    ) -> Attempt | State: ...
    def recent_turns(self, attempt: Attempt) -> list[tuple[str, str]]: ...
    def active(self, attempt: Attempt) -> dict[str, str]: ...
    def eligible(self, attempt: Attempt, ranked: list[State]) -> list[State]: ...
    def validate(self, attempt: Attempt, evidence: dict[str, str]) -> None: ...
    def finish(
        self,
        attempt: Attempt,
        evidence: dict[str, str],
        answer: str,
        citations: list[State],
        degraded: str | None,
    ) -> None: ...
    def fail(self, attempt: Attempt, *, interrupted: bool, code: str) -> None: ...


class ChatStore:
    def __init__(self, repo: SQLiteRepository, settings: Settings, fingerprint: str):
        self.repo, self.settings, self.fingerprint = repo, settings, fingerprint
        with closing(repo.connect()) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS chat_sessions (
                    id TEXT PRIMARY KEY, uid TEXT NOT NULL, title TEXT NOT NULL,
                    selected TEXT, created_at REAL NOT NULL, updated_at REAL NOT NULL,
                    next_sequence INTEGER NOT NULL DEFAULT 1
                );
                CREATE INDEX IF NOT EXISTS chat_sessions_owner ON chat_sessions(uid, id);
                CREATE TABLE IF NOT EXISTS chat_attempts (
                    id TEXT PRIMARY KEY, session_id TEXT NOT NULL, uid TEXT NOT NULL,
                    request_id TEXT NOT NULL, request_hash TEXT NOT NULL,
                    user_id TEXT NOT NULL, user_sequence INTEGER, question TEXT,
                    sequence INTEGER NOT NULL, created_at REAL NOT NULL,
                    status TEXT NOT NULL, lease_until REAL,
                    answer TEXT, citations TEXT, degraded TEXT, error_code TEXT,
                    FOREIGN KEY(session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE,
                    UNIQUE(uid, request_id), UNIQUE(session_id, sequence)
                );
                CREATE UNIQUE INDEX IF NOT EXISTS chat_only_one_stream
                    ON chat_attempts(session_id) WHERE status='streaming';
                CREATE INDEX IF NOT EXISTS chat_attempts_user ON chat_attempts(session_id, user_id);
                CREATE INDEX IF NOT EXISTS chat_completed_history
                    ON chat_attempts(session_id, sequence) WHERE status='complete';
                CREATE TABLE IF NOT EXISTS chat_quota (
                    kind TEXT NOT NULL, subject TEXT NOT NULL, bucket INTEGER NOT NULL,
                    used INTEGER NOT NULL, PRIMARY KEY(kind, subject)
                );
            """)

    @contextmanager
    def transaction(self, *, write: bool = True) -> Iterator[sqlite3.Connection]:
        with closing(self.repo.connect()) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA busy_timeout=5000")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    @staticmethod
    def owned(db: sqlite3.Connection, uid: str, session_id: str) -> sqlite3.Row:
        row: sqlite3.Row | None = db.execute(
            "SELECT * FROM chat_sessions WHERE uid=? AND id=?", (uid, session_id)
        ).fetchone()
        if row is None:
            raise Problem("NOT_FOUND", 404)
        return row

    @staticmethod
    def public_session(row: sqlite3.Row) -> State:
        return {
            "id": row["id"],
            "title": row["title"],
            "selected_document_ids": json.loads(row["selected"]) if row["selected"] else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def validate_selection(
        self, db: sqlite3.Connection, uid: str, selected: list[str] | None
    ) -> None:
        if selected:
            check_selection(self.repo.read_workspace(db, uid), selected)

    def create(self, uid: str, title: str, selected: list[str] | None) -> State:
        session_id, now = uuid4().hex, time.time()
        with self.transaction() as db:
            self.validate_selection(db, uid, selected)
            db.execute(
                "INSERT INTO chat_sessions(id,uid,title,selected,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?)",
                (session_id, uid, title, json.dumps(selected), now, now),
            )
            return self.public_session(self.owned(db, uid, session_id))

    def list_sessions(self, uid: str, cursor: str, limit: int) -> State:
        with self.transaction(write=False) as db:
            rows = db.execute(
                "SELECT * FROM chat_sessions WHERE uid=? AND id>? ORDER BY id LIMIT ?",
                (uid, cursor, limit + 1),
            ).fetchall()
            return {
                "items": [self.public_session(row) for row in rows[:limit]],
                "next_cursor": rows[limit - 1]["id"] if len(rows) > limit else None,
            }

    def patch(self, uid: str, session_id: str, changes: State) -> State:
        with self.transaction() as db:
            current = self.owned(db, uid, session_id)
            if "selected_document_ids" in changes:
                self.validate_selection(db, uid, changes["selected_document_ids"])
                selection = json.dumps(changes["selected_document_ids"])
            else:
                selection = current["selected"]
            db.execute(
                "UPDATE chat_sessions SET title=?,selected=?,updated_at=? WHERE id=?",
                (changes.get("title", current["title"]), selection, time.time(), session_id),
            )
            return self.public_session(self.owned(db, uid, session_id))

    def delete(self, uid: str, session_id: str) -> None:
        with self.transaction() as db:
            self.owned(db, uid, session_id)
            db.execute("DELETE FROM chat_sessions WHERE id=?", (session_id,))

    @staticmethod
    def recover(db: sqlite3.Connection, session_id: str, now: float) -> None:
        db.execute(
            "UPDATE chat_attempts SET status='interrupted',lease_until=NULL,"
            "error_code='GENERATION_INTERRUPTED' WHERE session_id=? AND status='streaming' "
            "AND lease_until<=?",
            (session_id, now),
        )

    @staticmethod
    def message(row: sqlite3.Row, *, user: bool = False) -> State:
        if user:
            return dict(
                id=row["user_id"],
                sequence=row["user_sequence"],
                role="user",
                content=row["question"],
                status="complete",
                created_at=row["created_at"],
            )
        return dict(
            id=row["id"],
            sequence=row["sequence"],
            user_message_id=row["user_id"],
            role="assistant",
            content=row["answer"],
            status=row["status"],
            created_at=row["created_at"],
            citations=json.loads(row["citations"] or "[]"),
            client_request_id=row["request_id"],
            error_code=row["error_code"],
            rerank_degraded=row["degraded"],
        )

    def messages(self, uid: str, session_id: str, cursor: int, limit: int) -> State:
        with self.transaction() as db:
            self.owned(db, uid, session_id)
            self.recover(db, session_id, time.time())
            rows = db.execute(
                "SELECT *, sequence AS seq, 0 AS is_user FROM chat_attempts "
                "WHERE session_id=? AND sequence>? UNION ALL "
                "SELECT *, user_sequence AS seq, 1 AS is_user FROM chat_attempts "
                "WHERE session_id=? AND user_sequence>? ORDER BY seq LIMIT ?",
                (session_id, cursor, session_id, cursor, limit + 1),
            ).fetchall()
            return {
                "items": [self.message(row, user=bool(row["is_user"])) for row in rows[:limit]],
                "next_cursor": str(rows[limit - 1]["seq"]) if len(rows) > limit else None,
            }

    @staticmethod
    def reserve(db: sqlite3.Connection, kind: str, subject: str, bucket: int, limit: int) -> None:
        row = db.execute(
            "INSERT INTO chat_quota VALUES(?,?,?,1) "
            "ON CONFLICT(kind,subject) DO UPDATE SET bucket=excluded.bucket, "
            "used=CASE WHEN bucket=excluded.bucket THEN used+1 ELSE 1 END "
            "WHERE bucket<excluded.bucket OR (bucket=excluded.bucket AND used<?) RETURNING used",
            (kind, subject, bucket, limit),
        ).fetchone()
        if row is None:
            raise Problem("CHAT_QUOTA", 429, True)

    def begin(
        self, uid: str, session_id: str, request_id: str, content: str, retry_of: str | None
    ) -> Attempt | State:
        signature = request_signature(session_id, content, retry_of)
        with self.transaction() as db:
            session = self.owned(db, uid, session_id)
            now = time.time()
            self.recover(db, session_id, now)
            previous = db.execute(
                "SELECT * FROM chat_attempts WHERE uid=? AND request_id=?", (uid, request_id)
            ).fetchone()
            if previous:
                if previous["request_hash"] != signature:
                    raise Problem("IDEMPOTENCY_CONFLICT", 409)
                return self.message(previous)
            if db.execute(
                "SELECT 1 FROM chat_attempts WHERE session_id=? AND status='streaming'",
                (session_id,),
            ).fetchone():
                raise Problem("GENERATION_ACTIVE", 409, True)

            sequence = session["next_sequence"]
            question: str | None = content
            user_sequence: int | None = sequence
            user_id = uuid4().hex
            if retry_of is not None:
                original = db.execute(
                    "SELECT * FROM chat_attempts WHERE session_id=? AND id=?",
                    (session_id, retry_of),
                ).fetchone()
                if original is None:
                    raise Problem("NOT_FOUND", 404)
                user_id = original["user_id"]
                attempts = db.execute(
                    "SELECT question,status FROM chat_attempts WHERE session_id=? "
                    "AND user_id=? ORDER BY sequence LIMIT 4",
                    (session_id, user_id),
                ).fetchall()
                if (
                    len(attempts) >= 4
                    or attempts[-1]["status"] not in ("failed", "interrupted")
                    or attempts[0]["question"] != content
                ):
                    raise Problem("RETRY_NOT_ALLOWED", 409)
                question, user_sequence = None, None
            else:
                sequence += 1
            self.reserve(
                db, "user_day", uid, int(now // 86400), self.settings.max_chat_requests_per_user_day
            )
            self.reserve(
                db,
                "shared_minute",
                "",
                int(now // 60),
                self.settings.max_chat_requests_shared_minute,
            )
            message_id = uuid4().hex
            db.execute(
                "INSERT INTO chat_attempts(id,session_id,uid,request_id,request_hash,user_id,"
                "user_sequence,question,sequence,created_at,status,lease_until) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,'streaming',?)",
                (
                    message_id,
                    session_id,
                    uid,
                    request_id,
                    signature,
                    user_id,
                    user_sequence,
                    question,
                    sequence,
                    now,
                    now + LEASE_SECONDS,
                ),
            )
            db.execute(
                "UPDATE chat_sessions SET next_sequence=?,updated_at=? WHERE id=?",
                (sequence + 1, now, session_id),
            )
            return Attempt(
                uid, session_id, message_id, request_id, content, json.loads(session["selected"])
            )

    def recent_turns(self, attempt: Attempt) -> list[tuple[str, str]]:
        with self.transaction(write=False) as db:
            self.check(db, attempt, {})
            rows = db.execute(
                "SELECT original.question, completed.answer FROM ("
                "SELECT user_id, sequence, answer FROM chat_attempts "
                "WHERE session_id=? AND status='complete' AND sequence < "
                "(SELECT sequence FROM chat_attempts WHERE id=?) ORDER BY sequence DESC LIMIT ?"
                ") AS completed JOIN chat_attempts AS original "
                "ON original.session_id=? AND original.user_id=completed.user_id "
                "AND original.user_sequence IS NOT NULL ORDER BY completed.sequence DESC",
                (attempt.session_id, attempt.message_id, HISTORY_LIMIT, attempt.session_id),
            )
            return [(row["question"], row["answer"]) for row in rows]

    def active(self, attempt: Attempt) -> dict[str, str]:
        with self.transaction(write=False) as db:
            self.check(db, attempt, {})
            workspace = self.repo.read_workspace(db, attempt.uid)
            return active_versions(workspace, attempt.selected, self.fingerprint)

    def eligible(self, attempt: Attempt, ranked: list[State]) -> list[State]:
        with self.transaction(write=False) as db:
            self.check(db, attempt, {})
            state = self.repo.read_workspace(db, attempt.uid)
            active = active_versions(state, attempt.selected, self.fingerprint)
            return eligible_hits(state, active, ranked)

    def check(self, db: sqlite3.Connection, attempt: Attempt, evidence: dict[str, str]) -> None:
        if not db.execute(
            "SELECT 1 FROM chat_attempts WHERE id=? AND session_id=? AND uid=? "
            "AND status='streaming' AND lease_until>?",
            (attempt.message_id, attempt.session_id, attempt.uid, time.time()),
        ).fetchone():
            raise Problem("GENERATION_INTERRUPTED", 409, True)
        if evidence:
            state = self.repo.read_workspace(db, attempt.uid)
            active = active_versions(state, attempt.selected, self.fingerprint)
            check_evidence(active, evidence)

    def validate(self, attempt: Attempt, evidence: dict[str, str]) -> None:
        with self.transaction(write=False) as db:
            self.check(db, attempt, evidence)

    def finish(
        self,
        attempt: Attempt,
        evidence: dict[str, str],
        answer: str,
        citations: list[State],
        degraded: str | None,
    ) -> None:
        with self.transaction() as db:
            self.check(db, attempt, evidence)
            db.execute(
                "UPDATE chat_attempts SET status='complete',lease_until=NULL,answer=?,"
                "citations=?,degraded=? WHERE id=?",
                (answer, json.dumps(citations), degraded, attempt.message_id),
            )

    def fail(self, attempt: Attempt, *, interrupted: bool, code: str) -> None:
        with self.transaction() as db:
            now = time.time()
            db.execute(
                "UPDATE chat_attempts SET "
                "status=CASE WHEN lease_until<=? THEN 'interrupted' ELSE ? END,"
                "error_code=CASE WHEN lease_until<=? THEN 'GENERATION_INTERRUPTED' ELSE ? END,"
                "lease_until=NULL "
                "WHERE id=? AND uid=? AND session_id=? AND status='streaming'",
                (
                    now,
                    "interrupted" if interrupted else "failed",
                    now,
                    code,
                    attempt.message_id,
                    attempt.uid,
                    attempt.session_id,
                ),
            )
