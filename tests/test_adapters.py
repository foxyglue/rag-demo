import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
import requests

from shared.index import GeminiBM25Encoder, QdrantIndex
from shared.lifecycle import FirestoreRepository, Problem, SQLiteRepository, empty_state
from shared.pipeline import REAL_PIPELINE, pipeline_fingerprint
from shared.storage import GCSStorage


def test_firestore_callback_and_rollback_boundary(monkeypatch: pytest.MonkeyPatch) -> None:
    from google.cloud import firestore

    record: dict[str, Any] = {}
    ref = MagicMock()
    ref.get.return_value.to_dict.side_effect = lambda: record.copy()
    client = MagicMock()
    client.collection.return_value.document.return_value = ref
    client.transaction.return_value.set.side_effect = lambda r, value: record.update(value)
    monkeypatch.setattr(firestore, "transactional", lambda fn: fn)
    repo = FirestoreRepository(client)
    repo.mutate("alice", lambda s: s["documents"].update({"test": {"id": "test"}}))
    assert repo.mutate("alice", lambda s: s["documents"]["test"]["id"]) == "test"
    client.transaction.return_value.set.reset_mock()

    def rejected(state: dict[str, Any]) -> None:
        state["documents"].clear()
        raise Problem("TEST_ABORT")

    with pytest.raises(Problem, match="TEST_ABORT"):
        repo.mutate("alice", rejected)
    client.transaction.return_value.set.assert_not_called()
    assert json.loads(record["body"])["documents"]


def test_gcs_generation_precondition_and_scoped_cleanup() -> None:
    bucket = MagicMock()
    bucket.blob.return_value.generation = 3
    storage = GCSStorage(bucket)
    assert storage.put("generated/version/source.pdf", b"synthetic") == "3"
    bucket.blob.return_value.upload_from_string.assert_called_once_with(
        b"synthetic", if_generation_match=0, timeout=30
    )
    blob = MagicMock(generation=3)
    bucket.list_blobs.return_value = [blob]
    storage.delete_prefix("generated/version")
    bucket.list_blobs.assert_called_once_with(prefix="generated/version/", timeout=30)
    blob.delete.assert_called_once_with(if_generation_match=3, timeout=30)


def test_gemini_contract_shared_quota_and_input_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def post(self: Any, url: str, **kwargs: Any) -> Any:
        calls.append((url, kwargs))
        payload = (
            {"totalTokens": 10}
            if url.endswith(":countTokens")
            else {"embedding": {"values": [1.0] * 768}}
        )
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload)

    monkeypatch.setattr(requests.Session, "post", post)
    sparse = SimpleNamespace(embed=lambda texts: iter([SimpleNamespace(indices=[2], values=[1.0])]))
    repo = SQLiteRepository(tmp_path / "shared-quota.sqlite")
    encoder = GeminiBM25Encoder("synthetic-key", sparse, repo, (2, 100, 2))
    dense, vector = encoder.encode("synthetic text")
    assert len(dense) == 768 and vector == {"indices": [2], "values": [1.0]}
    assert calls[1][1]["json"]["taskType"] == "RETRIEVAL_DOCUMENT"
    assert calls[1][1]["json"]["outputDimensionality"] == 768
    other_instance = GeminiBM25Encoder("synthetic-key", sparse, repo, (2, 100, 2))
    with pytest.raises(Problem, match="PROVIDER_QUOTA"):
        other_instance.encode("synthetic text")
    assert len(calls) == 2
    with pytest.raises(Problem, match="EMBEDDING_INPUT_LIMIT"):
        encoder.encode("x" * 2048)


def test_qdrant_schema_and_exact_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def request(self: Any, method: str, url: str, **kwargs: Any) -> Any:
        calls.append((method, url, kwargs))
        payload = {
            "result": {
                "config": {
                    "params": {
                        "vectors": {"dense": {"size": 768, "distance": "Cosine"}},
                        "sparse_vectors": {"sparse": {"modifier": "idf"}},
                    }
                }
            }
        }
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload)

    monkeypatch.setattr(requests.Session, "request", request)
    fingerprint = pipeline_fingerprint(REAL_PIPELINE)
    index = QdrantIndex(
        "https://synthetic.cloud.qdrant.io", "synthetic-key", "rag_" + fingerprint[:16], fingerprint
    )
    index.delete("alice", "doc", "version")
    assert calls[-1][2]["json"]["filter"] == {
        "must": [
            {"key": "owner_id", "match": {"value": "alice"}},
            {"key": "document_id", "match": {"value": "doc"}},
            {"key": "version_id", "match": {"value": "version"}},
        ]
    }
    with pytest.raises(Problem, match="INCOMPATIBLE_COLLECTION"):
        QdrantIndex(
            "https://synthetic.cloud.qdrant.io", "synthetic-key", "rag_chunks_v1", fingerprint
        )


def test_metadata_bound_is_not_unbounded(tmp_path: Path) -> None:
    repo = SQLiteRepository(tmp_path / "bounded.sqlite")
    with pytest.raises(Problem, match="METADATA_LIMIT"):
        repo.mutate("alice", lambda s: s.update(oversize="x" * 800_001))
    assert repo.mutate("alice", lambda s: s) == empty_state()
