import hashlib
import json
import time
from collections.abc import Callable
from typing import Any
from uuid import uuid4

from shared.config import Settings
from shared.lifecycle import Problem, Repository, State, document, job_record, owner_key
from shared.storage import ObjectStorage
from shared.validation import validate_isolated


class Documents:
    def __init__(
        self,
        repo: Repository,
        storage: ObjectStorage,
        fingerprint: str,
        validator: Callable[[str, str, bytes], dict[str, Any]] = validate_isolated,
        settings: Settings | None = None,
    ):
        self.repo, self.storage, self.fingerprint = repo, storage, fingerprint
        self.validator = validator
        self.limits = settings or Settings(_env_file=None)  # type: ignore[call-arg]

    def get(self, uid: str, doc_id: str) -> State:
        return self.repo.mutate(uid, lambda state: document(state, doc_id).copy())

    def job(self, uid: str, job_id: str) -> State:
        return self.repo.mutate(uid, lambda state: job_record(state, job_id).copy())

    def upload(
        self,
        uid: str,
        name: str,
        mime: str,
        data: bytes,
        ocr: str,
        key: str,
        doc_id: str | None = None,
        reindex: bool = False,
        intent: str | None = None,
    ) -> State:
        if len(data) > self.limits.max_file_mb * 1024**2:
            raise Problem("FILE_LIMIT", 413)
        if ocr not in ("auto", "off", "force"):
            raise Problem("INVALID_OCR", 422)
        metadata = self.validator(name, mime, data)
        if metadata["page_count"] is not None and metadata["page_count"] > self.limits.max_pages:
            raise Problem("PAGE_LIMIT", 413)
        if metadata["extension"] != ".pdf" and ocr == "force":
            raise Problem("OCR_FORCE_PDF_ONLY", 422)
        if not key or len(key) > 128:
            raise Problem("IDEMPOTENCY_KEY_REQUIRED", 422)
        checksum = hashlib.sha256(data).hexdigest()
        request_hash = (
            intent
            or hashlib.sha256(
                json.dumps([doc_id, reindex, name, mime, checksum, ocr, self.fingerprint]).encode()
            ).hexdigest()
        )
        request_key = "upload:" + key
        now = time.time()

        def reserve(state: State) -> State:
            previous = state["requests"].get(request_key)
            if previous:
                if previous["hash"] != request_hash:
                    raise Problem("IDEMPOTENCY_CONFLICT")
                prior_job = job_record(state, previous["result"]["job_id"])
                prior_doc = document(state, prior_job["document_id"])
                if (
                    not prior_job["source_ready"]
                    and prior_job["state"] in ("FAILED", "QUEUED")
                    and prior_doc["lifecycle_state"] == "ACTIVE"
                    and prior_doc["pending_version_id"] == prior_job["version_id"]
                ):
                    active = sum(
                        j["state"] in ("QUEUED", "RUNNING")
                        for j in state["jobs"].values()
                        if j["id"] != prior_job["id"]
                    )
                    if active >= self.limits.max_active_jobs_per_user:
                        raise Problem("JOB_QUOTA", 429, True)
                    prior_job.update(state="QUEUED", last_error=None)
                    return dict(previous["result"])
                return dict(previous["result"], existing=True)
            if len(state["requests"]) >= 500:
                raise Problem("METADATA_LIMIT", 429)
            doc = document(state, doc_id) if doc_id else None
            if doc and doc["lifecycle_state"] != "ACTIVE":
                raise Problem("DOCUMENT_DELETED", 404)
            if doc and not reindex:
                for version_id in (doc["pending_version_id"], doc["active_version_id"]):
                    version = state["versions"].get(version_id)
                    if version and all(
                        (
                            version["sha256"] == checksum,
                            version["ocr_mode"] == ocr,
                            version["pipeline_fingerprint"] == self.fingerprint,
                            version["state"] in ("UPLOADING", "QUEUED", "PROCESSING", "READY"),
                        )
                    ):
                        result = self.result(doc["id"], version_id, version["job_id"])
                        state["requests"][request_key] = {"hash": request_hash, "result": result}
                        return dict(result, existing=True)
            if doc and doc["pending_version_id"]:
                pending = state["versions"][doc["pending_version_id"]]
                if pending["state"] not in ("FAILED", "OBSOLETE"):
                    raise Problem("PENDING_VERSION")
            live = [d for d in state["documents"].values() if d["lifecycle_state"] != "DELETED"]
            if not doc and len(live) >= self.limits.max_documents_per_user:
                raise Problem("DOCUMENT_QUOTA", 429)
            used = sum(
                v["bytes"] + v.get("artifact_bytes", 0)
                for v in state["versions"].values()
                if not v["cleaned"]
            )
            if used + len(data) > self.limits.max_storage_mb_per_user * 1024**2:
                raise Problem("STORAGE_QUOTA", 429)
            active = sum(j["state"] in ("QUEUED", "RUNNING") for j in state["jobs"].values())
            if active >= self.limits.max_active_jobs_per_user:
                raise Problem("JOB_QUOTA", 429, True)
            identifier = doc_id or uuid4().hex
            version_id, job_id = uuid4().hex, uuid4().hex
            prefix = f"workspaces/{owner_key(uid)}/documents/{identifier}/versions/{version_id}"
            version = dict(
                metadata,
                id=version_id,
                document_id=identifier,
                bytes=len(data),
                artifact_bytes=0,
                sha256=checksum,
                prefix=prefix,
                gcs_path=prefix + "/original/source" + metadata["extension"],
                gcs_generation=None,
                parsed_path=None,
                ocr_mode=ocr,
                cleaned=False,
                pipeline_fingerprint=self.fingerprint,
                state="UPLOADING",
                chunk_count=0,
                error_code=None,
                job_id=job_id,
                created_at=now,
                max_chunks=self.limits.max_chunks,
            )
            if doc is None:
                doc = dict(
                    id=identifier,
                    display_name=name,
                    active_version_id=None,
                    pending_version_id=None,
                    lifecycle_state="ACTIVE",
                    created_at=now,
                    updated_at=now,
                )
                state["documents"][identifier] = doc
            elif doc["pending_version_id"]:
                state["versions"][doc["pending_version_id"]]["state"] = "OBSOLETE"
            doc.update(pending_version_id=version_id, latest_job_id=job_id, updated_at=now)
            state["versions"][version_id] = version
            state["jobs"][job_id] = dict(
                id=job_id,
                document_id=identifier,
                version_id=version_id,
                op="ingest",
                state="QUEUED",
                attempts=0,
                fence=0,
                lease_expiry=0,
                next_attempt=now,
                retryable=False,
                last_error=None,
                created_at=now,
                source_ready=False,
            )
            result = self.result(identifier, version_id, job_id)
            state["requests"][request_key] = {"hash": request_hash, "result": result}
            return result

        result = self.repo.mutate(uid, reserve)
        if result.pop("existing", False):
            return result
        version = self.repo.mutate(uid, lambda s: s["versions"][result["version_id"]].copy())
        try:
            generation = self.storage.put(version["gcs_path"], data)

            def uploaded(state: State) -> None:
                doc = document(state, result["document_id"])
                v = state["versions"][result["version_id"]]
                j = job_record(state, result["job_id"])
                if doc["lifecycle_state"] == "ACTIVE" and doc["pending_version_id"] == v["id"]:
                    v.update(state="QUEUED", gcs_generation=generation)
                    j["source_ready"] = True

            self.repo.mutate(uid, uploaded)
        except Exception:

            def failed(state: State) -> None:
                j = job_record(state, result["job_id"])
                if j["state"] == "QUEUED":
                    j.update(state="FAILED", last_error="UPLOAD_FAILED", retryable=True)
                    state["versions"][j["version_id"]].update(
                        state="FAILED", error_code="UPLOAD_FAILED"
                    )

            self.repo.mutate(uid, failed)
            raise Problem("UPLOAD_FAILED", 503, True) from None
        return result

    @staticmethod
    def result(doc_id: str, version_id: str | None, job_id: str) -> State:
        return {
            "document_id": doc_id,
            "version_id": version_id,
            "job_id": job_id,
            "status": "QUEUED",
        }

    def reindex(self, uid: str, doc_id: str, ocr: str | None, key: str) -> State:
        doc = self.get(uid, doc_id)
        # Request replay must work even after the active pointer has advanced.
        previous = self.repo.mutate(uid, lambda s: s["requests"].get("upload:reindex:" + key))
        signature = json.dumps([doc_id, ocr, self.fingerprint])
        if previous:
            if previous["hash"] != signature:
                raise Problem("IDEMPOTENCY_CONFLICT")
            return dict(previous["result"])
        if doc["lifecycle_state"] != "ACTIVE" or not doc["active_version_id"]:
            raise Problem("NO_ACTIVE_VERSION")
        version = self.repo.mutate(uid, lambda s: s["versions"][doc["active_version_id"]].copy())
        result = self.upload(
            uid,
            version["original_name"],
            version["mime"],
            self.storage.get(version["gcs_path"]),
            ocr or version["ocr_mode"],
            "reindex:" + key,
            doc_id,
            True,
            signature,
        )
        return result

    def delete(self, uid: str, doc_id: str, key: str) -> State:
        def tombstone(state: State) -> State:
            doc = document(state, doc_id)
            request_key = "delete:" + key
            previous = state["requests"].get(request_key)
            if previous:
                if previous["hash"] != doc_id:
                    raise Problem("IDEMPOTENCY_CONFLICT")
                return dict(previous["result"])
            if doc["lifecycle_state"] != "ACTIVE":
                return self.result(doc_id, None, doc["latest_job_id"])
            now, job_id = time.time(), uuid4().hex
            for job in state["jobs"].values():
                if job["document_id"] == doc_id and job["state"] in ("QUEUED", "RUNNING", "FAILED"):
                    job.update(state="CANCELLED", fence=job["fence"] + 1, retryable=False)
            doc.update(
                lifecycle_state="DELETING",
                active_version_id=None,
                pending_version_id=None,
                latest_job_id=job_id,
                deleted_at=now,
                updated_at=now,
            )
            state["jobs"][job_id] = dict(
                id=job_id,
                document_id=doc_id,
                version_id=None,
                op="delete",
                state="QUEUED",
                attempts=0,
                fence=0,
                lease_expiry=0,
                next_attempt=now,
                retryable=False,
                last_error=None,
                created_at=now,
                source_ready=True,
            )
            result = self.result(doc_id, None, job_id)
            state["requests"][request_key] = {"hash": doc_id, "result": result}
            return result

        if not key or len(key) > 128:
            raise Problem("IDEMPOTENCY_KEY_REQUIRED", 422)
        return self.repo.mutate(uid, tombstone)

    def retry(self, uid: str, job_id: str, key: str | None = None) -> State:
        def retry_job(state: State) -> State:
            job = job_record(state, job_id)
            request_key = "retry:" + (key or job_id)
            previous = state["requests"].get(request_key)
            if previous:
                if previous["hash"] != job_id:
                    raise Problem("IDEMPOTENCY_CONFLICT")
                return dict(previous["result"])
            doc = document(state, job["document_id"])
            if job["op"] == "ingest" and (
                doc["lifecycle_state"] != "ACTIVE" or doc["pending_version_id"] != job["version_id"]
            ):
                raise Problem("JOB_SUPERSEDED")
            if job["state"] == "QUEUED":
                result = self.result(job["document_id"], job["version_id"], job_id)
                state["requests"][request_key] = {"hash": job_id, "result": result}
                return result
            if (
                sum(j["state"] in ("QUEUED", "RUNNING") for j in state["jobs"].values())
                >= self.limits.max_active_jobs_per_user
            ):
                raise Problem("JOB_QUOTA", 429, True)
            if (
                job["state"] != "FAILED"
                or not job["retryable"]
                or job["attempts"] >= self.limits.max_job_retries + 1
            ):
                raise Problem("RETRY_NOT_ALLOWED")
            job.update(state="QUEUED", next_attempt=time.time())
            if job["version_id"]:
                state["versions"][job["version_id"]].update(state="QUEUED", error_code=None)
            result = self.result(job["document_id"], job["version_id"], job_id)
            state["requests"][request_key] = {"hash": job_id, "result": result}
            return result

        return self.repo.mutate(uid, retry_job)

    def source(self, uid: str, doc_id: str, version_id: str) -> tuple[bytes, str]:
        def authorized(state: State) -> State:
            doc = document(state, doc_id)
            if doc["lifecycle_state"] != "ACTIVE" or doc["active_version_id"] != version_id:
                raise Problem("SOURCE_UNAVAILABLE", 404)
            version = state["versions"].get(version_id)
            if not version or version["document_id"] != doc_id or version["state"] != "READY":
                raise Problem("SOURCE_UNAVAILABLE", 404)
            return dict(version)

        version = self.repo.mutate(uid, authorized)
        data = self.storage.get(version["gcs_path"])
        if hashlib.sha256(data).hexdigest() != version["sha256"]:
            raise Problem("CHECKSUM_MISMATCH", 503)
        self.repo.mutate(uid, authorized)
        return data, version["mime"]

    def rename(self, uid: str, doc_id: str, name: str) -> State:
        if not name.strip() or len(name) > 180 or any(ord(c) < 32 for c in name):
            raise Problem("INVALID_NAME", 422)

        def change(state: State) -> State:
            doc = document(state, doc_id)
            if doc["lifecycle_state"] != "ACTIVE":
                raise Problem("NOT_FOUND", 404)
            doc.update(display_name=name.strip(), updated_at=time.time())
            return doc.copy()

        return self.repo.mutate(uid, change)
