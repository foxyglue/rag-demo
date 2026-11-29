import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import httpx2 as httpx
import pytest
from pydantic import SecretStr

from scripts import phase2_smoke
from scripts.phase2_checks import CheckError, SetupSettings
from scripts.phase2_smoke import (
    CHAT_MODEL,
    DOCUMENTS,
    MODEL,
    QUERY,
    gcp_smoke,
    normalize,
    openrouter_smoke,
    qdrant_smoke,
    rerank_smoke,
    sparse_payload,
    validate_free_model,
)


@pytest.mark.parametrize("values", [[0.0] * 768, [math.nan] * 768, [1.0], [True] * 768])
def test_invalid_vector_rejected(values: list[Any]) -> None:
    with pytest.raises(CheckError):
        normalize(values)


def test_embedding_normalization() -> None:
    result = normalize([2.0] * 768)
    assert len(result) == 768
    assert math.isclose(sum(value * value for value in result), 1, rel_tol=1e-12)


@pytest.mark.parametrize(
    "model",
    [
        {"id": "paid-model", "pricing": {"prompt": "0", "completion": "0"}},
        {"id": "test:free", "pricing": {"prompt": "0.1", "completion": "0"}},
        {"id": "test:free", "pricing": {"prompt": "0", "completion": "0", "request": "1"}},
        {"id": "test:free", "pricing": {}},
    ],
)
def test_catalog_must_confirm_free_pricing(model: dict[str, Any]) -> None:
    with pytest.raises(CheckError):
        validate_free_model(model)


def test_synthetic_roundtrips_use_create_only_and_conditional_cleanup() -> None:
    state: dict[str, Any] = {}
    settings = cast(SetupSettings, type("Settings", (), {"gcs_bucket_name": "synthetic-bucket"})())

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "storage.googleapis.com":
            if request.method == "POST":
                assert request.url.params["ifGenerationMatch"] == "0"
                assert request.url.params["name"].startswith("_phase2_smoke/")
                state["object"] = request.content
                return httpx.Response(200, json={"generation": "123"})
            if request.method == "DELETE":
                assert request.url.params["ifGenerationMatch"] == "123"
                del state["object"]
                return httpx.Response(204)
            if "object" not in state:
                return httpx.Response(404)
            return httpx.Response(200, content=state["object"])
        assert "/documents/_phase2_smoke" in request.url.path
        if request.method == "POST":
            state["fields"] = json.loads(request.content)["fields"]
            return httpx.Response(200, json={"updateTime": "2026-01-01T00:00:00Z"})
        if request.method == "DELETE":
            assert request.url.params["currentDocument.updateTime"] == "2026-01-01T00:00:00Z"
            del state["fields"]
            return httpx.Response(204)
        if "fields" not in state:
            return httpx.Response(404)
        return httpx.Response(200, json={"fields": state["fields"]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert all(gcp_smoke(settings, client).values())
    assert not state


def test_openrouter_smoke_is_bounded_and_free_only() -> None:
    chat_calls = 0
    rerank_calls = 0
    settings = cast(
        SetupSettings,
        type("Settings", (), {"openrouter_api_key": SecretStr("synthetic-key")})(),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal chat_calls, rerank_calls
        if request.method == "GET":
            if request.url.path.endswith("/key"):
                return httpx.Response(200, json={"data": {}})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": model, "pricing": {"prompt": "0", "completion": "0"}}
                        for model in (
                            CHAT_MODEL,
                            "nvidia/nemotron-3.5-rerank-8b:free",
                        )
                    ]
                },
            )
        body = json.loads(request.content)
        assert body["model"].endswith(":free")
        assert body["provider"]["allow_fallbacks"] is False
        assert body["provider"]["max_price"] == {"prompt": 0, "completion": 0}
        if request.url.path.endswith("/rerank"):
            rerank_calls += 1
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"index": 0, "relevance_score": 0.9},
                        {"index": 1, "relevance_score": 0.1},
                    ]
                },
            )
        chat_calls += 1
        assert body["max_tokens"] == 64
        if body.get("stream"):
            return httpx.Response(
                200,
                text=('data: {"choices":[{"delta":{"content":"PHASE2_OK"}}]}\n\ndata: [DONE]\n\n'),
            )
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "synthetic"}}], "usage": {"cost": 0}}
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = openrouter_smoke(settings, client)
        assert rerank_smoke(settings, client)["inference_requests"] == 1
    assert result["inference_requests"] == 3
    assert (chat_calls, rerank_calls) == (3, 1)


def test_qdrant_query_failure_cleans_only_new_test_collection(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".cache").mkdir()
    vector = [1.0] + [0.0] * 767
    (tmp_path / ".cache/phase2_vectors.json").write_text(
        json.dumps(
            {
                "model": MODEL,
                "documents": DOCUMENTS,
                "query": QUERY,
                "vectors": [vector, vector],
                "query_vector": vector,
            }
        ),
        encoding="utf-8",
    )
    embedding = SimpleNamespace(indices=[1], values=[1.0])
    fake_model = SimpleNamespace(
        embed=lambda texts: iter([embedding, embedding]), query_embed=lambda text: iter([embedding])
    )
    monkeypatch.setitem(
        sys.modules,
        "fastembed",
        SimpleNamespace(
            SparseTextEmbedding=lambda **kwargs: fake_model,
        ),
    )
    settings = cast(
        SetupSettings,
        SimpleNamespace(
            qdrant_url="https://synthetic.cloud.qdrant.io",
            qdrant_api_key=SecretStr("synthetic"),
        ),
    )
    deleted = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal deleted
        assert request.url.path.startswith("/collections/phase2_smoke_")
        if request.method == "GET":
            return httpx.Response(404)
        if request.method == "POST":
            return httpx.Response(500, text="synthetic-sensitive-provider-body")
        if request.method == "DELETE":
            deleted = True
        return httpx.Response(200, json={"result": True})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CheckError):
            qdrant_smoke(settings, client)
    assert deleted


def test_sparse_payload_converts_iterables_to_plain_json_lists() -> None:
    result = sparse_payload(SimpleNamespace(indices=iter([1, 2]), values=iter([0.5, 1.0])))
    assert json.loads(json.dumps(result)) == {"indices": [1, 2], "values": [0.5, 1.0]}


def test_no_scope_never_loads_credentials_or_makes_requests(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(sys, "argv", ["phase2_smoke"])

    def unexpected_settings() -> None:
        raise AssertionError("Credentials must not be read")

    monkeypatch.setattr(phase2_smoke, "SetupSettings", unexpected_settings)
    assert phase2_smoke.main() == 1
    assert "Select an explicit smoke-check scope" in capsys.readouterr().err


def test_nonstream_read_failure_still_cleans_the_created_object() -> None:
    deleted = False
    settings = cast(SetupSettings, SimpleNamespace(gcs_bucket_name="synthetic-bucket"))

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal deleted
        if request.method == "POST":
            return httpx.Response(200, json={"generation": "123"})
        if request.method == "DELETE":
            assert request.url.params["ifGenerationMatch"] == "123"
            deleted = True
            return httpx.Response(204)
        return httpx.Response(500, text="synthetic-sensitive-body")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CheckError, match="GCS read mismatch"):
            gcp_smoke(settings, client)
    assert deleted
