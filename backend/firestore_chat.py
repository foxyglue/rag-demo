"""Firestore chat with document lifecycle checks in the same transaction."""

import time
from typing import Any
from uuid import uuid4

from backend.chat_store import (
    HISTORY_LIMIT,
    LEASE_SECONDS,
    Attempt,
    active_versions,
    check_evidence,
    check_selection,
    eligible_hits,
    request_signature,
)
from shared.config import Settings
from shared.lifecycle import FirestoreRepository, Problem, State, owner_key


class FirestoreChatStore:
    def __init__(self, repo: FirestoreRepository, settings: Settings, fingerprint: str):
        self.repo, self.settings, self.fingerprint = repo, settings, fingerprint

    def owner(self, uid: str) -> Any:
        return self.repo.client.collection("chat_owners").document(owner_key(uid))

    def sessions(self, uid: str) -> Any:
        return self.owner(uid).collection("sessions")

    def request(self, uid: str, request_id: str) -> Any:
        return self.owner(uid).collection("requests").document(owner_key(request_id))

    @staticmethod
    def read(ref: Any, tx: Any) -> State | None:
        record: State | None = ref.get(transaction=tx, timeout=3).to_dict()
        return record

    def owned(self, tx: Any, ref: Any) -> State:
        session = self.read(ref, tx)
        if not session or "visible_id" not in session:
            raise Problem("NOT_FOUND", 404)
        return session

    @staticmethod
    def public_session(session: State) -> State:
        return {
            k: session[k]
            for k in ("id", "title", "selected_document_ids", "created_at", "updated_at")
        }

    @staticmethod
    def public_message(message: State) -> State:
        data = {
            k: message[k] for k in ("id", "sequence", "role", "content", "status", "created_at")
        }
        if message["role"] == "assistant":
            data.update(
                {
                    k: message[k]
                    for k in (
                        "user_message_id",
                        "citations",
                        "client_request_id",
                        "error_code",
                        "rerank_degraded",
                    )
                }
            )
        return data

    def create(self, uid: str, title: str, selected: list[str] | None) -> State:
        ref = self.sessions(uid).document(uuid4().hex)
        now = time.time()
        session = dict(
            id=ref.id,
            visible_id=ref.id,
            title=title,
            selected_document_ids=selected,
            created_at=now,
            updated_at=now,
            next_sequence=1,
            lease=None,
        )

        def create(tx: Any) -> State:
            if selected:
                check_selection(self.repo.read_workspace(tx, uid), selected)
            tx.create(ref, session)
            return self.public_session(session)

        return self.repo.transaction(create)

    def list_sessions(self, uid: str, cursor: str, limit: int) -> State:
        query = self.sessions(uid).order_by("visible_id")
        rows = query.start_after({"visible_id": cursor}).limit(limit + 1).get(timeout=3)
        items = [self.public_session(row.to_dict()) for row in rows[:limit]]
        return {"items": items, "next_cursor": items[-1]["id"] if len(rows) > limit else None}

    def patch(self, uid: str, session_id: str, changes: State) -> State:
        ref = self.sessions(uid).document(session_id)

        def patch(tx: Any) -> State:
            session = self.owned(tx, ref)
            selected = changes.get("selected_document_ids")
            if selected:
                check_selection(self.repo.read_workspace(tx, uid), selected)
            update = dict(changes, updated_at=time.time())
            tx.update(ref, update)
            return self.public_session(dict(session, **update))

        return self.repo.transaction(patch)

    def delete(self, uid: str, session_id: str) -> None:
        ref = self.sessions(uid).document(session_id)
        messages = ref.collection("messages")

        def hide(tx: Any) -> None:
            if self.read(ref, tx) is None:
                raise Problem("NOT_FOUND", 404)
            tx.set(ref, {"id": session_id})

        def purge(tx: Any) -> bool:
            rows = messages.order_by("sequence").limit(32).get(transaction=tx, timeout=3)
            if not rows:
                tx.delete(ref)
                return False
            requests = []
            for row in rows:
                message = row.to_dict()
                if message["role"] == "assistant":
                    request_ref = self.request(uid, message["client_request_id"])
                    pointer = self.read(request_ref, tx)
                    if pointer == {"session_id": session_id, "message_id": row.id}:
                        requests.append(request_ref)
            for request_ref in requests:
                tx.delete(request_ref)
            for row in rows:
                tx.delete(row.reference)
            return True

        self.repo.transaction(hide)
        while self.repo.transaction(purge):
            pass  # A retry of DELETE can resume from the tombstone if cleanup stops early.

    @staticmethod
    def expired(session: State, now: float) -> str | None:
        lease = session["lease"]
        return str(lease["id"]) if lease and lease["until"] <= now else None

    def messages(self, uid: str, session_id: str, cursor: int, limit: int) -> State:
        ref = self.sessions(uid).document(session_id)
        messages = ref.collection("messages")

        def page(tx: Any) -> State:
            session = self.owned(tx, ref)
            expired = self.expired(session, time.time())
            rows = (
                messages.order_by("sequence")
                .start_after({"sequence": cursor})
                .limit(limit + 1)
                .get(transaction=tx, timeout=3)
            )
            items = [self.public_message(row.to_dict()) for row in rows[:limit]]
            if expired:
                update = dict(status="interrupted", error_code="GENERATION_INTERRUPTED")
                tx.update(messages.document(expired), update)
                tx.update(ref, {"lease": None})
                for item in items:
                    if item["id"] == expired:
                        item.update(update)
            return {
                "items": items,
                "next_cursor": str(items[-1]["sequence"]) if len(rows) > limit else None,
            }

        return self.repo.transaction(page)

    def quota(self, tx: Any, ref: Any, bucket: int, limit: int) -> State:
        previous = self.read(ref, tx) or {"bucket": bucket, "used": 0}
        used = previous["used"] if previous["bucket"] == bucket else 0
        if previous["bucket"] > bucket or used >= limit:
            raise Problem("CHAT_QUOTA", 429, True)
        return {"bucket": bucket, "used": used + 1}

    def begin(
        self, uid: str, session_id: str, request_id: str, content: str, retry_of: str | None
    ) -> Attempt | State:
        ref = self.sessions(uid).document(session_id)
        messages = ref.collection("messages")
        assistant = messages.document(uuid4().hex)
        original = messages.document(uuid4().hex)
        request_ref = self.request(uid, request_id)
        digest = request_signature(session_id, content, retry_of)
        user_quota = self.owner(uid).collection("quota").document("day")
        shared_quota = self.repo.client.collection("chat_quota").document("shared_minute")

        def admit(tx: Any) -> Attempt | State:
            session = self.owned(tx, ref)
            now = time.time()
            expired = self.expired(session, now)
            interruption = dict(status="interrupted", error_code="GENERATION_INTERRUPTED")
            pointer = self.read(request_ref, tx)
            if pointer:
                if pointer["session_id"] == session_id:
                    previous = self.read(messages.document(pointer["message_id"]), tx)
                    if previous is None or previous["request_hash"] != digest:
                        raise Problem("IDEMPOTENCY_CONFLICT", 409)
                    if expired:
                        tx.update(messages.document(expired), interruption)
                        tx.update(ref, {"lease": None})
                        if previous["id"] == expired:
                            previous.update(interruption)
                    return self.public_message(previous)
                other = self.read(self.sessions(uid).document(pointer["session_id"]), tx)
                if other and "visible_id" in other:
                    raise Problem("IDEMPOTENCY_CONFLICT", 409)
            if session["lease"] and not expired:
                raise Problem("GENERATION_ACTIVE", 409, True)

            sequence, user_ref, attempt_count = session["next_sequence"], original, 1
            if retry_of is None:
                sequence += 1
            else:
                target = self.read(messages.document(retry_of), tx)
                if not target or target["role"] != "assistant":
                    raise Problem("NOT_FOUND", 404)
                user_ref = messages.document(target["user_message_id"])
                user = self.read(user_ref, tx)
                if user is None or user["content"] != content or user["attempt_count"] >= 4:
                    raise Problem("RETRY_NOT_ALLOWED", 409)
                latest_id = user["latest_attempt_id"]
                latest = self.read(messages.document(latest_id), tx)
                if not latest or (
                    latest_id != expired and latest["status"] not in ("failed", "interrupted")
                ):
                    raise Problem("RETRY_NOT_ALLOWED", 409)
                attempt_count = user["attempt_count"] + 1

            daily = self.quota(
                tx, user_quota, int(now // 86400), self.settings.max_chat_requests_per_user_day
            )
            minute = self.quota(
                tx, shared_quota, int(now // 60), self.settings.max_chat_requests_shared_minute
            )
            if expired:
                tx.update(messages.document(expired), interruption)
            tx.set(user_quota, daily)
            tx.set(shared_quota, minute)
            tx.set(request_ref, {"session_id": session_id, "message_id": assistant.id})
            link = dict(latest_attempt_id=assistant.id, attempt_count=attempt_count)
            if retry_of is None:
                tx.create(
                    user_ref,
                    dict(
                        link,
                        id=user_ref.id,
                        sequence=sequence - 1,
                        role="user",
                        content=content,
                        status="complete",
                        created_at=now,
                    ),
                )
            else:
                tx.update(user_ref, link)
            tx.create(
                assistant,
                dict(
                    id=assistant.id,
                    sequence=sequence,
                    role="assistant",
                    content=None,
                    status="streaming",
                    created_at=now,
                    user_message_id=user_ref.id,
                    client_request_id=request_id,
                    citations=[],
                    error_code=None,
                    rerank_degraded=None,
                    request_hash=digest,
                ),
            )
            tx.update(
                ref,
                dict(
                    next_sequence=sequence + 1,
                    updated_at=now,
                    lease={"id": assistant.id, "until": now + LEASE_SECONDS},
                ),
            )
            return Attempt(
                uid, session_id, assistant.id, request_id, content, session["selected_document_ids"]
            )

        return self.repo.transaction(admit)

    def leased(self, tx: Any, ref: Any, attempt: Attempt) -> State:
        session = self.read(ref, tx)
        lease = session.get("lease") if session else None
        if not lease or lease["id"] != attempt.message_id or lease["until"] <= time.time():
            raise Problem("GENERATION_INTERRUPTED", 409, True)
        assert session is not None
        return session

    def recent_turns(self, attempt: Attempt) -> list[tuple[str, str]]:
        ref = self.sessions(attempt.uid).document(attempt.session_id)
        messages = ref.collection("messages")

        def history(tx: Any) -> list[tuple[str, str]]:
            self.leased(tx, ref, attempt)
            rows = (
                messages.order_by("completed_sequence", direction="DESCENDING")
                .limit(HISTORY_LIMIT)
                .get(transaction=tx, timeout=3)
            )
            answers = [row.to_dict() for row in rows]
            if not answers:
                return []
            originals = self.repo.client.get_all(
                [messages.document(answer["user_message_id"]) for answer in answers],
                transaction=tx,
                timeout=3,
            )
            questions = {
                row.id: row.to_dict()["content"] for row in originals if row and row.exists
            }
            return [
                (questions[answer["user_message_id"]], answer["content"])
                for answer in answers
                if answer["user_message_id"] in questions
            ]

        return self.repo.transaction(history)

    def active(self, attempt: Attempt) -> dict[str, str]:
        ref = self.sessions(attempt.uid).document(attempt.session_id)

        def active(tx: Any) -> dict[str, str]:
            self.leased(tx, ref, attempt)
            state = self.repo.read_workspace(tx, attempt.uid)
            return active_versions(state, attempt.selected, self.fingerprint)

        return self.repo.transaction(active)

    def eligible(self, attempt: Attempt, ranked: list[State]) -> list[State]:
        ref = self.sessions(attempt.uid).document(attempt.session_id)

        def eligible(tx: Any) -> list[State]:
            self.leased(tx, ref, attempt)
            state = self.repo.read_workspace(tx, attempt.uid)
            return eligible_hits(
                state, active_versions(state, attempt.selected, self.fingerprint), ranked
            )

        return self.repo.transaction(eligible)

    def check(self, tx: Any, ref: Any, attempt: Attempt, evidence: dict[str, str]) -> None:
        self.leased(tx, ref, attempt)
        if evidence:
            state = self.repo.read_workspace(tx, attempt.uid)
            check_evidence(active_versions(state, attempt.selected, self.fingerprint), evidence)

    def validate(self, attempt: Attempt, evidence: dict[str, str]) -> None:
        ref = self.sessions(attempt.uid).document(attempt.session_id)
        self.repo.transaction(lambda tx: self.check(tx, ref, attempt, evidence))

    def finish(
        self,
        attempt: Attempt,
        evidence: dict[str, str],
        answer: str,
        citations: list[State],
        degraded: str | None,
    ) -> None:
        ref = self.sessions(attempt.uid).document(attempt.session_id)

        def finish(tx: Any) -> None:
            self.check(tx, ref, attempt, evidence)
            message = ref.collection("messages").document(attempt.message_id)
            current = self.read(message, tx)
            if current is None:
                raise Problem("GENERATION_INTERRUPTED", 409, True)
            self.leased(tx, ref, attempt)
            tx.update(
                message,
                dict(
                    status="complete",
                    content=answer,
                    citations=citations,
                    rerank_degraded=degraded,
                    completed_sequence=current["sequence"],
                ),
            )
            tx.update(ref, {"lease": None})

        self.repo.transaction(finish)

    def fail(self, attempt: Attempt, *, interrupted: bool, code: str) -> None:
        ref = self.sessions(attempt.uid).document(attempt.session_id)

        def fail(tx: Any) -> None:
            session = self.read(ref, tx)
            lease = session.get("lease") if session else None
            if not lease or lease["id"] != attempt.message_id:
                return
            expired = lease["until"] <= time.time()
            message = ref.collection("messages").document(attempt.message_id)
            tx.update(
                message,
                dict(
                    status="interrupted" if interrupted or expired else "failed",
                    error_code="GENERATION_INTERRUPTED" if expired else code,
                ),
            )
            tx.update(ref, {"lease": None})

        self.repo.transaction(fail)
