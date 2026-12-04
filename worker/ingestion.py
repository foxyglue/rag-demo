import hashlib
import json
import queue
import time
from typing import Protocol
from uuid import NAMESPACE_URL, uuid5

from shared.documents import Documents
from shared.index import Encoder, VectorIndex
from shared.lifecycle import Problem, State, document, job_record
from shared.pipeline import PIPELINE, REAL_PIPELINE, pipeline_fingerprint


class Parser(Protocol):
    def parse(self, data: bytes, version: State) -> State: ...


class LocalQueue:
    """Bounded, process-local, non-durable dispatch hints; metadata is authoritative."""

    def __init__(self, capacity: int = 2):
        self.items: queue.Queue[tuple[str, str]] = queue.Queue(maxsize=capacity)

    def enqueue(self, uid: str, job_id: str) -> bool:
        try:
            self.items.put_nowait((uid, job_id))
            return True
        except queue.Full:
            return False


class Ingestion:
    def __init__(self, documents: Documents, parser: Parser, encoder: Encoder, index: VectorIndex):
        self.documents, self.parser, self.encoder, self.index = documents, parser, encoder, index
        self.repo, self.storage = documents.repo, documents.storage

    def claim(self, uid: str, job_id: str, now: float) -> State | None:
        def claim(state: State) -> State | None:
            job = job_record(state, job_id)
            doc = document(state, job["document_id"])
            if (
                job["state"] in ("SUCCEEDED", "CANCELLED", "FAILED")
                or job["next_attempt"] > now
                or (job["state"] == "RUNNING" and job["lease_expiry"] > now)
            ):
                return None
            if job["attempts"] >= self.documents.limits.max_job_retries + 1:
                job.update(state="FAILED", last_error="RETRIES_EXHAUSTED", retryable=False)
                if job["version_id"]:
                    state["versions"][job["version_id"]].update(
                        state="FAILED", error_code="RETRIES_EXHAUSTED"
                    )
                return None
            if job["op"] == "ingest":
                if (
                    doc["lifecycle_state"] != "ACTIVE"
                    or doc["pending_version_id"] != job["version_id"]
                ):
                    job.update(state="CANCELLED", fence=job["fence"] + 1)
                    return None
                if not job["source_ready"]:
                    return None
                state["versions"][job["version_id"]]["state"] = "PROCESSING"
            job.update(
                state="RUNNING",
                attempts=job["attempts"] + 1,
                fence=job["fence"] + 1,
                lease_expiry=now + 300,
                started_at=now,
            )
            return dict(job)

        return self.repo.mutate(uid, claim)

    @staticmethod
    def fenced(state: State, job: State, now: float) -> State:
        current = job_record(state, job["id"])
        doc = document(state, job["document_id"])
        if (
            current["state"] != "RUNNING"
            or current["fence"] != job["fence"]
            or current["lease_expiry"] <= now
            or (
                job["op"] == "ingest"
                and (
                    doc["lifecycle_state"] != "ACTIVE"
                    or doc["pending_version_id"] != job["version_id"]
                )
            )
        ):
            raise Problem("STALE_WORKER", 409, True)
        return current

    def process(self, uid: str, job_id: str) -> bool:
        job = self.claim(uid, job_id, time.time())
        if job is None:
            return False
        try:
            if job["op"] == "delete":
                self.cleanup_document(uid, job["document_id"])

                def deleted(state: State) -> None:
                    current = self.fenced(state, job, time.time())
                    document(state, job["document_id"])["lifecycle_state"] = "DELETED"
                    current.update(state="SUCCEEDED", finished_at=time.time(), retryable=False)

                self.repo.mutate(uid, deleted)
                return True
            version = self.repo.mutate(uid, lambda s: dict(s["versions"][job["version_id"]]))
            if version["pipeline_fingerprint"] != self.documents.fingerprint:
                raise Problem("PIPELINE_MISMATCH", 422)
            data = self.storage.get(version["gcs_path"])
            if hashlib.sha256(data).hexdigest() != version["sha256"]:
                raise Problem("CHECKSUM_MISMATCH", 422)
            parsed = self.parser.parse(data, version)
            chunks = parsed["chunks"]
            if not 0 < len(chunks) <= version.get("max_chunks", 2000):
                raise Problem("CHUNK_LIMIT", 422)
            attempt_prefix = version["prefix"] + f"/parsed/{job['fence']}"
            parsed_bytes = json.dumps(parsed["docling"]).encode()
            if len(parsed_bytes) > 32 * 1024**2:
                raise Problem("ARTIFACT_LIMIT", 422)
            # Reserve a bounded manifest allowance before any external artifact writes.
            reservation = len(parsed_bytes) + 100_000

            def reserve_artifact(state: State) -> None:
                self.fenced(state, job, time.time())
                used = sum(
                    v["bytes"] + v.get("artifact_bytes", 0)
                    for v in state["versions"].values()
                    if not v["cleaned"]
                )
                if used + reservation > self.documents.limits.max_storage_mb_per_user * 1024**2:
                    raise Problem("STORAGE_QUOTA", 429)
                target = state["versions"][job["version_id"]]
                target["artifact_bytes"] = target.get("artifact_bytes", 0) + reservation

            self.repo.mutate(uid, reserve_artifact)
            parsed_path = attempt_prefix + "/docling.json"
            self.storage.put(parsed_path, parsed_bytes)
            expected: set[str] = set()
            for i, chunk in enumerate(chunks):
                self.repo.mutate(uid, lambda s: self.fenced(s, job, time.time()))
                text = chunk["contextualized_text"]
                if (
                    not text.strip()
                    or len(text.encode()) > 1800
                    or not chunk["raw_text"].strip()
                    or not chunk["source_item_refs"]
                ):
                    raise Problem("INVALID_CHUNK", 422)
                dense, sparse = self.encoder.encode(text)
                point_id = str(
                    uuid5(
                        NAMESPACE_URL,
                        json.dumps(
                            [
                                uid,
                                job["document_id"],
                                job["version_id"],
                                self.documents.fingerprint,
                                i,
                            ]
                        ),
                    )
                )
                expected.add(point_id)
                self.index.upsert(
                    [
                        {
                            "id": point_id,
                            "vector": {"dense": dense, "sparse": sparse},
                            "payload": dict(
                                chunk,
                                owner_id=uid,
                                document_id=job["document_id"],
                                version_id=job["version_id"],
                                chunk_index=i,
                                pipeline_fingerprint=self.documents.fingerprint,
                            ),
                        }
                    ]
                )
            if self.index.ids(uid, job["document_id"], job["version_id"]) != expected:
                raise Problem("INDEX_INCOMPLETE", 503, True)
            manifest = {
                "source_sha256": version["sha256"],
                "pipeline_fingerprint": self.documents.fingerprint,
                "pipeline": REAL_PIPELINE
                if self.documents.fingerprint == pipeline_fingerprint(REAL_PIPELINE)
                else PIPELINE,
                "ocr": parsed.get("ocr"),
                "point_ids": sorted(expected),
                "chunk_count": len(chunks),
                "page_count": parsed.get("page_count"),
            }
            manifest_path = attempt_prefix + "/manifest.json"
            manifest_bytes = json.dumps(manifest).encode()
            if len(manifest_bytes) > 100_000:
                raise Problem("ARTIFACT_LIMIT", 422)
            self.storage.put(manifest_path, manifest_bytes)

            def activate(state: State) -> None:
                current = self.fenced(state, job, time.time())
                doc = document(state, job["document_id"])
                if doc["active_version_id"]:
                    state["versions"][doc["active_version_id"]]["state"] = "OBSOLETE"
                state["versions"][job["version_id"]].update(
                    state="READY",
                    chunk_count=len(chunks),
                    parsed_path=parsed_path,
                    manifest_path=manifest_path,
                    indexed_at=time.time(),
                    error_code=None,
                )
                state["versions"][job["version_id"]]["artifact_bytes"] -= 100_000 - len(
                    manifest_bytes
                )
                doc.update(
                    active_version_id=job["version_id"],
                    pending_version_id=None,
                    updated_at=time.time(),
                )
                current.update(
                    state="SUCCEEDED", finished_at=time.time(), retryable=False, last_error=None
                )

            self.repo.mutate(uid, activate)
        except Exception as error:
            code = error.code if isinstance(error, Problem) else "INGESTION_UNAVAILABLE"
            retryable = error.retryable if isinstance(error, Problem) else True

            def failed(state: State) -> None:
                current = job_record(state, job_id)
                if current["state"] != "RUNNING" or current["fence"] != job["fence"]:
                    return
                retry = (
                    retryable and current["attempts"] < self.documents.limits.max_job_retries + 1
                )
                current.update(
                    state="QUEUED" if retry else "FAILED",
                    last_error=code,
                    retryable=retry,
                    next_attempt=time.time() + min(60, 5 * 2 ** current["attempts"]),
                )
                if current["version_id"]:
                    state["versions"][current["version_id"]].update(
                        state="QUEUED" if retry else "FAILED",
                        error_code=code,
                    )

            self.repo.mutate(uid, failed)
        # Cleanup is recoverable independently; a cleanup failure cannot undo activation.
        try:
            self.reconcile_cleanup(uid)
        except Exception:
            pass
        return True

    def cleanup_version(self, uid: str, version: State) -> None:
        self.index.delete(uid, version["document_id"], version["id"])
        self.storage.delete_prefix(version["prefix"])
        self.repo.mutate(uid, lambda s: s["versions"][version["id"]].update(cleaned=True))

    def cleanup_document(self, uid: str, doc_id: str) -> None:
        versions = self.repo.mutate(
            uid, lambda s: [dict(v) for v in s["versions"].values() if v["document_id"] == doc_id]
        )
        for version in versions:
            self.cleanup_version(uid, version)

    def reconcile_cleanup(self, uid: str) -> None:
        state = self.repo.mutate(uid, lambda s: s)
        for doc in state["documents"].values():
            if doc["lifecycle_state"] != "ACTIVE":
                # Revisit tombstones: an external upsert may complete after its lease was fenced.
                self.cleanup_document(uid, doc["id"])
            else:
                for version in state["versions"].values():
                    if (
                        version["document_id"] == doc["id"]
                        and version["state"] == "OBSOLETE"
                        and version["id"]
                        not in (doc["active_version_id"], doc["pending_version_id"])
                    ):
                        self.cleanup_version(uid, version)

    def recover(self, uid: str, now: float | None = None) -> list[str]:
        now = time.time() if now is None else now

        unfinished = self.repo.mutate(
            uid,
            lambda s: [
                dict(j)
                for j in s["jobs"].values()
                if j["op"] == "ingest"
                and not j["source_ready"]
                and j["state"] in ("QUEUED", "FAILED")
            ],
        )
        for job in unfinished:

            def read_version(state: State, job: State = job) -> State:
                return dict(state["versions"][job["version_id"]])

            version = self.repo.mutate(uid, read_version)
            try:
                data = self.storage.get(version["gcs_path"])
            except Exception:
                continue
            if hashlib.sha256(data).hexdigest() != version["sha256"]:
                continue

            def repair(state: State, job: State = job) -> None:
                current = job_record(state, job["id"])
                doc = document(state, job["document_id"])
                if (
                    current["state"] in ("QUEUED", "FAILED")
                    and not current["source_ready"]
                    and doc["lifecycle_state"] == "ACTIVE"
                    and doc["pending_version_id"] == job["version_id"]
                    and sum(
                        j["state"] in ("QUEUED", "RUNNING")
                        for j in state["jobs"].values()
                        if j["id"] != current["id"]
                    )
                    < self.documents.limits.max_active_jobs_per_user
                ):
                    current.update(source_ready=True, state="QUEUED", last_error=None)
                    state["versions"][job["version_id"]].update(state="QUEUED", error_code=None)

            self.repo.mutate(uid, repair)

        def recover(state: State) -> list[str]:
            pending = []
            for job in state["jobs"].values():
                if job["state"] not in ("QUEUED", "RUNNING"):
                    continue
                if job["op"] == "ingest" and not job["source_ready"]:
                    if now - job["created_at"] > 300:
                        job.update(state="FAILED", last_error="UPLOAD_INCOMPLETE", retryable=False)
                        state["versions"][job["version_id"]].update(
                            state="FAILED", error_code="UPLOAD_INCOMPLETE"
                        )
                    continue
                if job["state"] == "RUNNING" and job["lease_expiry"] > now:
                    continue
                if job["next_attempt"] <= now:
                    pending.append(job["id"])
            return pending

        self.reconcile_cleanup(uid)
        return self.repo.mutate(uid, recover)
