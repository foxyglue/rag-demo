import hashlib
import io
import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

from backend.main import create_app
from shared.documents import Documents
from shared.index import MockEncoder, SQLiteIndex, normalized
from shared.lifecycle import Problem, SQLiteRepository, State
from shared.pipeline import pipeline_fingerprint
from shared.storage import FileStorage
from shared.uploads import MIMES, validate_file
from worker.ingestion import Ingestion, LocalQueue

FIXTURES = Path(__file__).parent / "fixtures"


class SyntheticParser:
    def parse(self, data: bytes, version: State) -> State:
        return {
            "docling": {"synthetic": True},
            "page_count": version["page_count"],
            "chunks": [
                {
                    "raw_text": "Jakarta",
                    "contextualized_text": "Geography\nJakarta",
                    "heading_path": ["Geography"],
                    "page_numbers": None,
                    "source_item_refs": ["#/texts/0"],
                    "token_count": 17,
                }
            ],
        }


@pytest.fixture
def system(tmp_path: Path) -> tuple[Documents, Ingestion, SQLiteIndex]:
    documents = Documents(
        SQLiteRepository(tmp_path / "state.sqlite"),
        FileStorage(tmp_path / "objects"),
        pipeline_fingerprint(),
        validate_file,
    )
    index = SQLiteIndex(tmp_path / "index.sqlite")
    return documents, Ingestion(documents, SyntheticParser(), MockEncoder(), index), index


def add(
    documents: Documents,
    uid: str = "alice",
    key: str = "first",
    doc: str | None = None,
    name: str = "geography.pdf",
) -> State:
    data = (FIXTURES / name).read_bytes()
    return documents.upload(uid, name, MIMES[Path(name).suffix], data, "off", key, doc)


def test_duplicate_delivery_and_restart_keep_exact_points(
    system: tuple[Documents, Ingestion, SQLiteIndex],
) -> None:
    docs, worker, index = system
    result = add(docs)
    assert add(docs) == result
    assert worker.process("alice", result["job_id"])
    expected = index.ids("alice", result["document_id"], result["version_id"])
    assert len(expected) == 1
    assert not worker.process("alice", result["job_id"])
    assert index.ids("alice", result["document_id"], result["version_id"]) == expected
    repo = docs.repo
    assert isinstance(repo, SQLiteRepository)
    reopened = Documents(SQLiteRepository(repo.path), docs.storage, docs.fingerprint, validate_file)
    assert reopened.get("alice", result["document_id"])["active_version_id"] == result["version_id"]
    assert add(reopened, key="same-content", doc=result["document_id"]) == result


def test_idempotency_conflict_and_two_owners(
    system: tuple[Documents, Ingestion, SQLiteIndex],
) -> None:
    docs, _, _ = system
    result = add(docs)
    with pytest.raises(Problem, match="IDEMPOTENCY_CONFLICT"):
        add(docs, name="scanned.pdf")
    with pytest.raises(Problem, match="NOT_FOUND"):
        docs.get("bob", result["document_id"])
    with pytest.raises(Problem, match="NOT_FOUND"):
        docs.job("bob", result["job_id"])
    assert add(docs, "bob")["document_id"] != result["document_id"]


def test_failed_replacement_preserves_active_and_reindex_replay(
    system: tuple[Documents, Ingestion, SQLiteIndex],
) -> None:
    docs, worker, index = system
    first = add(docs)
    worker.process("alice", first["job_id"])
    replacement = add(docs, key="replace", doc=first["document_id"], name="scanned.pdf")

    class BrokenParser:
        def parse(self, data: bytes, version: State) -> State:
            raise Problem("MALFORMED_FILE", 422)

    worker.parser = BrokenParser()
    worker.process("alice", replacement["job_id"])
    assert docs.job("alice", replacement["job_id"])["state"] == "FAILED"
    assert docs.get("alice", first["document_id"])["active_version_id"] == first["version_id"]
    assert index.ids("alice", first["document_id"], first["version_id"])
    assert docs.source("alice", first["document_id"], first["version_id"])[0]
    worker.parser = SyntheticParser()
    rebuilt = docs.reindex("alice", first["document_id"], None, "rebuild")
    worker.process("alice", rebuilt["job_id"])
    assert docs.reindex("alice", first["document_id"], None, "rebuild") == rebuilt
    assert not index.ids("alice", first["document_id"], first["version_id"])
    with pytest.raises(Problem, match="SOURCE_UNAVAILABLE"):
        docs.source("alice", first["document_id"], first["version_id"])


def test_stale_worker_cannot_activate_newer_attempt(
    system: tuple[Documents, Ingestion, SQLiteIndex],
) -> None:
    docs, worker, _ = system
    result = add(docs)
    first = worker.claim("alice", result["job_id"], time.time())
    assert first
    docs.repo.mutate("alice", lambda s: s["jobs"][result["job_id"]].update(lease_expiry=0))
    second = worker.claim("alice", result["job_id"], time.time())
    assert second and second["fence"] > first["fence"]
    with pytest.raises(Problem, match="STALE_WORKER"):
        docs.repo.mutate("alice", lambda s: worker.fenced(s, first, time.time()))
    assert docs.get("alice", result["document_id"])["active_version_id"] is None


def test_delete_during_parse_cannot_resurrect(
    system: tuple[Documents, Ingestion, SQLiteIndex],
) -> None:
    docs, worker, index = system
    result = add(docs)
    other = add(docs, uid="bob")
    worker.process("bob", other["job_id"])

    class DeleteDuringParse(SyntheticParser):
        def parse(self, data: bytes, version: State) -> State:
            cleanup = docs.delete("alice", result["document_id"], "delete")
            worker.process("alice", cleanup["job_id"])
            return super().parse(data, version)

    worker.parser = DeleteDuringParse()
    worker.process("alice", result["job_id"])
    assert docs.get("alice", result["document_id"])["lifecycle_state"] == "DELETED"
    assert not index.ids("alice", result["document_id"], result["version_id"])
    assert index.ids("bob", other["document_id"], other["version_id"])
    with pytest.raises(Problem, match="JOB_SUPERSEDED"):
        docs.retry("alice", result["job_id"])


def test_recovery_retry_budget_and_bounded_queue(
    system: tuple[Documents, Ingestion, SQLiteIndex],
) -> None:
    docs, worker, _ = system
    result = add(docs)
    assert worker.recover("alice") == [result["job_id"]]
    q = LocalQueue(1)
    assert q.enqueue("alice", result["job_id"])
    assert not q.enqueue("alice", result["job_id"])

    class Outage:
        def parse(self, data: bytes, version: State) -> State:
            raise Problem("TEMPORARY", 503, True)

    worker.parser = Outage()
    for _ in range(4):
        worker.process("alice", result["job_id"])
        docs.repo.mutate("alice", lambda s: s["jobs"][result["job_id"]].update(next_attempt=0))
    job = docs.job("alice", result["job_id"])
    assert job["attempts"] == 4 and job["state"] == "FAILED"
    with pytest.raises(Problem, match="RETRY_NOT_ALLOWED"):
        docs.retry("alice", result["job_id"])


def test_transactional_pending_job_quota(system: tuple[Documents, Ingestion, SQLiteIndex]) -> None:
    docs, _, _ = system

    def upload(i: int) -> str:
        try:
            return str(add(docs, key=str(i))["job_id"])
        except Problem as error:
            return error.code

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(upload, range(6)))
    assert results.count("JOB_QUOTA") == 4
    assert len(docs.repo.mutate("alice", lambda s: s["documents"])) == 2


@pytest.mark.parametrize("name", ["geography.pdf", "geography.docx", "geography.pptx"])
def test_supported_validation_and_fixture_hash(name: str) -> None:
    data = (FIXTURES / name).read_bytes()
    manifest = json.loads((FIXTURES / "manifest.json").read_text())
    assert hashlib.sha256(data).hexdigest() == manifest[name]["sha256"]
    info = validate_file(name, MIMES[Path(name).suffix], data)
    assert info["page_count"] == (None if name.endswith("docx") else 1)


@pytest.mark.parametrize(
    "name,mime,data,code",
    [
        ("../evil.pdf", "application/pdf", b"", "INVALID_FILENAME"),
        ("evil.txt", "text/plain", b"", "UNSUPPORTED_FORMAT"),
        ("evil.pdf", "image/png", b"", "UNSUPPORTED_FORMAT"),
        ("evil.pdf", "application/pdf", b"%PDF-1.7\n%%EOF", "MALFORMED_FILE"),
        ("evil.docx", MIMES[".docx"], b"fake", "MALFORMED_FILE"),
    ],
)
def test_rejected_input(name: str, mime: str, data: bytes, code: str) -> None:
    with pytest.raises(Problem, match=code):
        validate_file(name, mime, data)


def test_encrypted_pdf_and_page_limit() -> None:
    reader = PdfReader(FIXTURES / "geography.pdf")
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    writer.encrypt("synthetic-test-password")
    output = io.BytesIO()
    writer.write(output)
    with pytest.raises(Problem, match="ENCRYPTED_FILE"):
        validate_file("locked.pdf", "application/pdf", output.getvalue())
    writer = PdfWriter()
    for _ in range(51):
        writer.add_page(reader.pages[0])
    output = io.BytesIO()
    writer.write(output)
    with pytest.raises(Problem, match="PAGE_LIMIT"):
        validate_file("long.pdf", "application/pdf", output.getvalue())


@pytest.mark.parametrize(
    "path,payload",
    [
        ("../evil.xml", b"<test/>"),
        ("bomb.xml", b"a" * 1_000_000),
        ("word/embeddings/evil.bin", b"bad"),
        ("word/evil.xml", b'<!DOCTYPE x [<!ENTITY a "boom">]><x>&a;</x>'),
        (
            "word/_rels/evil.rels",
            b'<Relationships><Relationship TargetMode="External" Target="file:///secret"/></Relationships>',
        ),
    ],
)
def test_unsafe_archives(path: str, payload: bytes) -> None:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(path, payload)
    with pytest.raises(Problem):
        validate_file("bad.docx", MIMES[".docx"], out.getvalue())


def test_api_auth_ownership_and_lifecycle(
    system: tuple[Documents, Ingestion, SQLiteIndex],
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    docs, worker, _ = system
    monkeypatch.chdir(tmp_path)

    def verified(token: str) -> str:
        if token not in ("alice", "bob"):
            raise Problem("INVALID_TOKEN", 401)
        return token

    with TestClient(create_app(docs, verified)) as client:
        assert client.get("/api/v1/documents").status_code == 401
        assert (
            client.get("/api/v1/documents", headers={"Authorization": "Bearer forged"}).status_code
            == 401
        )
        headers = {"Authorization": "Bearer alice", "Idempotency-Key": "upload"}
        response = client.post(
            "/api/v1/documents",
            headers=headers,
            files={
                "file": (
                    "geography.pdf",
                    (FIXTURES / "geography.pdf").read_bytes(),
                    "application/pdf",
                )
            },
            data={"ocr_mode": "off"},
        )
        assert response.status_code == 202, response.text
        result = response.json()
        doc_id = result["document_id"]
        worker.process("alice", result["job_id"])
        assert (
            client.get(f"/api/v1/documents/{doc_id}", headers=headers).json()["active_version_id"]
            == result["version_id"]
        )
        source = f"/api/v1/documents/{doc_id}/versions/{result['version_id']}/source"
        assert client.get(source, headers=headers).status_code == 200
        for path in (f"/api/v1/documents/{doc_id}", f"/api/v1/jobs/{result['job_id']}", source):
            assert client.get(path, headers={"Authorization": "Bearer bob"}).status_code == 404
        assert (
            client.patch(
                f"/api/v1/documents/{doc_id}",
                headers=headers,
                json={"display_name": "renamed", "uid": "bob"},
            ).status_code
            == 422
        )
        deleted = client.delete(f"/api/v1/documents/{doc_id}", headers=headers)
        assert deleted.status_code == 202
        assert client.get(source, headers=headers).status_code == 404
        assert client.post("/internal/jobs/run", json=result).status_code == 404


def test_normalization_rejects_nonfinite_and_zero() -> None:
    for values in ([0.0] * 768, [float("nan")] * 768, [1.0]):
        with pytest.raises(Problem):
            normalized(values)


def test_storage_path_escape(system: tuple[Documents, Ingestion, SQLiteIndex]) -> None:
    docs, _, _ = system
    with pytest.raises(Problem):
        docs.storage.put("../escape", b"synthetic")


def test_upload_commit_gap_is_recovered(system: tuple[Documents, Ingestion, SQLiteIndex]) -> None:
    docs, worker, _ = system
    result = add(docs)

    def simulate_crash(state: State) -> None:
        state["jobs"][result["job_id"]].update(source_ready=False)
        state["versions"][result["version_id"]]["state"] = "UPLOADING"

    docs.repo.mutate("alice", simulate_crash)
    assert worker.recover("alice") == [result["job_id"]]
    assert docs.job("alice", result["job_id"])["source_ready"]
    worker.process("alice", result["job_id"])
    assert docs.get("alice", result["document_id"])["active_version_id"] == result["version_id"]


def test_late_index_write_after_delete_is_cleaned(
    system: tuple[Documents, Ingestion, SQLiteIndex],
) -> None:
    docs, worker, index = system
    result = add(docs)

    class LateIndex:
        def upsert(self, points: list[dict[str, object]]) -> None:
            cleanup = docs.delete("alice", result["document_id"], "delete")
            worker.process("alice", cleanup["job_id"])
            index.upsert(points)

        def ids(self, uid: str, doc: str, version: str) -> set[str]:
            return index.ids(uid, doc, version)

        def delete(self, uid: str, doc: str, version: str) -> None:
            index.delete(uid, doc, version)

    worker.index = LateIndex()
    worker.process("alice", result["job_id"])
    assert not index.ids("alice", result["document_id"], result["version_id"])
    assert docs.get("alice", result["document_id"])["active_version_id"] is None


def test_expired_lease_recovery(system: tuple[Documents, Ingestion, SQLiteIndex]) -> None:
    docs, worker, _ = system
    result = add(docs)
    assert worker.claim("alice", result["job_id"], time.time())
    docs.repo.mutate("alice", lambda s: s["jobs"][result["job_id"]].update(lease_expiry=0))
    assert worker.recover("alice") == [result["job_id"]]
    worker.process("alice", result["job_id"])
    assert docs.job("alice", result["job_id"])["attempts"] == 2
    assert docs.job("alice", result["job_id"])["state"] == "SUCCEEDED"


def test_long_runtime_paths(tmp_path: Path) -> None:
    storage = FileStorage(tmp_path / ("long" * 20))
    key = "workspaces/" + "a" * 64 + "/documents/" + "b" * 32 + "/versions/" + "c" * 32 + "/source"
    storage.put(key, b"synthetic")
    assert storage.get(key) == b"synthetic"


def test_artifact_quota_is_reserved_before_write(
    system: tuple[Documents, Ingestion, SQLiteIndex],
) -> None:
    docs, worker, _ = system
    first = add(docs)
    worker.process("alice", first["job_id"])
    replacement = add(docs, key="replace", doc=first["document_id"], name="scanned.pdf")
    docs.limits.max_storage_mb_per_user = 1

    class LargeArtifact(SyntheticParser):
        def parse(self, data: bytes, version: State) -> State:
            parsed = super().parse(data, version)
            parsed["docling"] = {"synthetic": "x" * 1024**2}
            return parsed

    worker.parser = LargeArtifact()
    worker.process("alice", replacement["job_id"])
    assert docs.job("alice", replacement["job_id"])["last_error"] == "STORAGE_QUOTA"
    assert docs.get("alice", first["document_id"])["active_version_id"] == first["version_id"]


def test_source_checksum_is_rechecked(
    system: tuple[Documents, Ingestion, SQLiteIndex],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    docs, worker, _ = system
    result = add(docs)
    worker.process("alice", result["job_id"])
    monkeypatch.setattr(docs.storage, "get", lambda key: b"synthetic-corruption")
    with pytest.raises(Problem, match="CHECKSUM_MISMATCH"):
        docs.source("alice", result["document_id"], result["version_id"])
