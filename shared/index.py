import hashlib
import json
import math
import re
import sqlite3
from bisect import insort
from collections import Counter
from contextlib import closing
from pathlib import Path
from typing import Any, Protocol

import requests

from shared.lifecycle import Problem, Repository, State
from shared.pipeline import REAL_PIPELINE, pipeline_fingerprint


def normalized(values: list[float]) -> list[float]:
    if len(values) != 768 or any(not math.isfinite(x) for x in values):
        raise Problem("INVALID_EMBEDDING", 503, True)
    norm = math.sqrt(sum(x * x for x in values))
    if not math.isfinite(norm) or norm == 0:
        raise Problem("INVALID_EMBEDDING", 503, True)
    return [x / norm for x in values]


class Encoder(Protocol):
    def encode(self, text: str) -> tuple[list[float], dict[str, Any]]: ...


class MockEncoder:
    def encode(self, text: str) -> tuple[list[float], dict[str, Any]]:
        digest = hashlib.sha256(text.encode()).digest()
        dense = normalized([float(digest[i % 32] - 127) for i in range(768)])
        terms = Counter(
            int.from_bytes(hashlib.sha256(t.encode()).digest()[:4], "big")
            for t in re.findall(r"\w+", text.lower())
        )
        return dense, {"indices": sorted(terms), "values": [float(terms[t]) for t in sorted(terms)]}


class GeminiBM25Encoder:
    """Opt-in adapter, never selected by the mock-only application settings."""

    def __init__(self, key: str, sparse: Any, repo: Repository, limits: tuple[int, int, int]):
        if not key or any(limit <= 0 for limit in limits):
            raise Problem("PROVIDER_NOT_CONFIGURED", 503)
        self.key, self.sparse, self.repo, self.limits = key, sparse, repo, limits
        self.session = requests.Session()
        self.session.trust_env = False

    @staticmethod
    def sparse_encoder() -> Any:
        import importlib.metadata

        from fastembed import SparseTextEmbedding

        if importlib.metadata.version("fastembed") != "0.9.1":
            raise Problem("SPARSE_VERSION_MISMATCH", 503)
        return SparseTextEmbedding(
            model_name="Qdrant/bm25",
            disable_stemmer=True,
            stopwords=set(),
            k=1.2,
            b=0.75,
            avg_len=256,
            cache_dir=".cache/fastembed",
            local_files_only=True,
        )

    def reserve(self, tokens: int) -> None:
        import time

        now = int(time.time())
        minute, day = now // 60, now // 86400
        rpm, tpm, rpd = self.limits

        def reserve(state: State) -> None:
            windows = state.setdefault("provider_windows", {})
            for label, window, cost, maximum in (
                ("rpm", minute, 1, rpm),
                ("tpm", minute, tokens, tpm),
                ("rpd", day, 1, rpd),
            ):
                old = windows.get(label, {"window": window, "used": 0})
                used = old["used"] if old["window"] == window else 0
                if used + cost > maximum:
                    raise Problem("PROVIDER_QUOTA", 429, True)
                windows[label] = {"window": window, "used": used + cost}

        self.repo.mutate("__gemini_embedding_shared__", reserve)

    def encode(self, text: str) -> tuple[list[float], dict[str, Any]]:
        if not text.strip() or len(text.encode()) > 1800:
            raise Problem("EMBEDDING_INPUT_LIMIT", 422)
        root = "https://generativelanguage.googleapis.com/v1beta/models/gemini-embedding-001"
        headers = {"x-goog-api-key": self.key}
        try:
            self.reserve(0)
            count = self.session.post(
                root + ":countTokens",
                headers=headers,
                json={"contents": [{"parts": [{"text": text}]}]},
                timeout=20,
                allow_redirects=False,
            )
            count.raise_for_status()
            tokens = count.json()["totalTokens"]
            if type(tokens) is not int or not 0 < tokens <= 1800:
                raise Problem("EMBEDDING_INPUT_LIMIT", 422)
            self.reserve(tokens)
            response = self.session.post(
                root + ":embedContent",
                headers=headers,
                json={
                    "content": {"parts": [{"text": text}]},
                    "taskType": "RETRIEVAL_DOCUMENT",
                    "outputDimensionality": 768,
                },
                timeout=30,
                allow_redirects=False,
            )
            response.raise_for_status()
            dense = normalized(response.json()["embedding"]["values"])
            sparse = next(self.sparse.embed([text]))
            indices, values = [int(i) for i in sparse.indices], [float(v) for v in sparse.values]
            if (
                len(indices) != len(values)
                or len(set(indices)) != len(indices)
                or any(i < 0 for i in indices)
                or any(not math.isfinite(v) for v in values)
            ):
                raise Problem("INVALID_SPARSE", 503, True)
            return dense, {"indices": indices, "values": values}
        except Problem:
            raise
        except Exception:
            raise Problem("EMBEDDING_UNAVAILABLE", 503, True) from None


class VectorIndex(Protocol):
    def upsert(self, points: list[dict[str, Any]]) -> None: ...
    def ids(self, uid: str, doc: str, version: str) -> set[str]: ...
    def delete(self, uid: str, doc: str, version: str) -> None: ...


def reciprocal_rank_fusion(dense: list[State], sparse: list[State], limit: int) -> list[State]:
    scores: dict[str, float] = {}
    hits: dict[str, State] = {}
    for branch in (dense, sparse):
        for rank, hit in enumerate(branch, start=1):
            identifier = hit["chunk_id"]
            hits[identifier] = hit
            scores[identifier] = scores.get(identifier, 0.0) + 1 / (60 + rank)
    order = sorted(scores, key=lambda identifier: (-scores[identifier], identifier))
    return [hits[identifier] for identifier in order[:limit]]


class SQLiteIndex:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(path) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS points (id TEXT PRIMARY KEY, uid TEXT, "
                "doc TEXT, version TEXT, body TEXT)"
            )
            db.execute("CREATE INDEX IF NOT EXISTS points_workspace ON points(uid, doc, version)")

    def upsert(self, points: list[dict[str, Any]]) -> None:
        with sqlite3.connect(self.path, timeout=30) as db:
            for point in points:
                p = point["payload"]
                db.execute(
                    "INSERT OR REPLACE INTO points VALUES (?,?,?,?,?)",
                    (
                        point["id"],
                        p["owner_id"],
                        p["document_id"],
                        p["version_id"],
                        json.dumps(point),
                    ),
                )

    def ids(self, uid: str, doc: str, version: str) -> set[str]:
        with sqlite3.connect(self.path, timeout=30) as db:
            return {
                row[0]
                for row in db.execute(
                    "SELECT id FROM points WHERE uid=? AND doc=? AND version=?",
                    (uid, doc, version),
                )
            }

    def delete(self, uid: str, doc: str, version: str) -> None:
        with sqlite3.connect(self.path, timeout=30) as db:
            db.execute(
                "DELETE FROM points WHERE uid=? AND doc=? AND version=?", (uid, doc, version)
            )

    def search(
        self,
        uid: str,
        active: dict[str, str],
        fingerprint: str,
        query: tuple[list[float], State],
        dense_k: int,
        sparse_k: int,
    ) -> tuple[list[State], list[State]]:
        if not active:
            return [], []
        query_dense, query_sparse = query
        weights = dict(zip(query_sparse["indices"], query_sparse["values"], strict=True))
        dense: list[tuple[float, str, State]] = []
        sparse: list[tuple[float, str, State]] = []
        pairs = ", ".join("(?, ?)" for _ in active)
        params = [value for pair in active.items() for value in pair]
        # shortcut: exact scan for the bounded local index, use a vector service for scale.
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            rows = db.execute(
                f"SELECT id, doc, version, body FROM points WHERE uid=? "
                f"AND (doc, version) IN (VALUES {pairs})",
                [uid, *params],
            )
            for identifier, doc, version, body in rows:
                point = json.loads(body)
                payload = point["payload"]
                if (
                    payload.get("owner_id") != uid
                    or payload.get("document_id") != doc
                    or payload.get("version_id") != version
                    or payload.get("pipeline_fingerprint") != fingerprint
                ):
                    continue
                hit = dict(payload, chunk_id=identifier)
                vector = point["vector"]
                cosine = math.fsum(q * p for q, p in zip(query_dense, vector["dense"], strict=True))
                terms = vector["sparse"]
                dot = math.fsum(
                    weights.get(term, 0.0) * value
                    for term, value in zip(terms["indices"], terms["values"], strict=True)
                )
                for branch, score, k in ((dense, cosine, dense_k), (sparse, dot, sparse_k)):
                    if not math.isfinite(score) or (branch is sparse and score <= 0):
                        continue
                    insort(branch, (-score, identifier, hit))
                    if len(branch) > k:
                        branch.pop()
        return [hit for _, _, hit in dense], [hit for _, _, hit in sparse]


class QdrantIndex:
    def __init__(self, url: str, key: str, collection: str, fingerprint: str):
        from urllib.parse import urlsplit

        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or parsed.path not in ("", "/")
            or not re.fullmatch(r"[a-zA-Z0-9_]+", collection)
            or not collection.endswith(fingerprint[:16])
            or fingerprint != pipeline_fingerprint(REAL_PIPELINE)
        ):
            raise Problem("INCOMPATIBLE_COLLECTION", 503)
        self.root = url.rstrip("/") + "/collections/" + collection
        self.fingerprint = fingerprint
        self.session = requests.Session()
        self.session.trust_env = False
        self.session.headers["api-key"] = key
        schema = self.call("GET", "")["result"]["config"]["params"]
        dense = schema["vectors"].get("dense", {})
        if (
            dense.get("size") != 768
            or dense.get("distance") != "Cosine"
            or schema.get("sparse_vectors", {}).get("sparse", {}).get("modifier") != "idf"
        ):
            raise Problem("INCOMPATIBLE_COLLECTION", 503)

    def call(self, method: str, path: str, body: Any = None) -> Any:
        try:
            response = self.session.request(
                method, self.root + path, json=body, timeout=30, allow_redirects=False
            )
            response.raise_for_status()
            return response.json()
        except Exception:
            raise Problem("INDEX_UNAVAILABLE", 503, True) from None

    @staticmethod
    def filters(uid: str, doc: str, version: str) -> dict[str, Any]:
        return {
            "must": [
                {"key": k, "match": {"value": v}}
                for k, v in (
                    ("owner_id", uid),
                    ("document_id", doc),
                    ("version_id", version),
                )
            ]
        }

    def upsert(self, points: list[dict[str, Any]]) -> None:
        if any(p["payload"].get("pipeline_fingerprint") != self.fingerprint for p in points):
            raise Problem("INCOMPATIBLE_COLLECTION", 503)
        self.call("PUT", "/points?wait=true", {"points": points})

    def ids(self, uid: str, doc: str, version: str) -> set[str]:
        result = self.call(
            "POST",
            "/points/scroll",
            {
                "filter": self.filters(uid, doc, version),
                "limit": 2001,
                "with_payload": False,
                "with_vector": False,
            },
        )["result"]
        if result.get("next_page_offset"):
            raise Problem("INDEX_MANIFEST_LIMIT", 503)
        return {str(point["id"]) for point in result["points"]}

    def delete(self, uid: str, doc: str, version: str) -> None:
        self.call("POST", "/points/delete?wait=true", {"filter": self.filters(uid, doc, version)})
