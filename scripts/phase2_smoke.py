"""Opt-in synthetic smoke checks, separate from the mock-only application."""

import argparse
import json
import math
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import httpx2 as httpx

from scripts.phase2_checks import (
    GEMINI_PROJECT,
    PROJECT,
    CheckError,
    SetupSettings,
    adc_token,
    cloud_cli,
    request_json,
)
from shared.config import load_settings

DOCUMENTS = ["Jakarta adalah ibu kota Indonesia.", "Paris is the capital of France."]
QUERY = "Apa ibu kota Indonesia?"
VECTOR_CACHE = Path(".cache/phase2_vectors.json")
MODEL = "gemini-embedding-001"
CHAT_MODEL = "nvidia/nemotron-3.5-super-vl:free"


def require(condition: bool, message: str) -> None:
    if not condition:
        raise CheckError(message)


def normalize(values: Any) -> list[float]:
    require(isinstance(values, list) and len(values) == 768, "Invalid embedding dimensions")
    require(
        all(type(value) in (int, float) and math.isfinite(value) for value in values),
        "Invalid embedding numbers",
    )
    norm = math.sqrt(sum(value * value for value in values))
    require(norm > 0 and math.isfinite(norm), "Invalid embedding norm")
    return [float(value / norm) for value in values]


def sparse_payload(embedding: Any) -> dict[str, Any]:
    indices = [int(value) for value in embedding.indices]
    values = [float(value) for value in embedding.values]
    require(
        len(indices) == len(values) and len(set(indices)) == len(indices), "Invalid sparse shape"
    )
    require(all(index >= 0 for index in indices), "Invalid sparse indices")
    require(all(math.isfinite(value) for value in values), "Invalid sparse values")
    return {"indices": indices, "values": values}


def gcp_smoke(settings: SetupSettings, client: httpx.Client) -> dict[str, bool]:
    nonce = uuid4().hex
    name = f"_phase2_smoke/{nonce}.txt"
    encoded_name = quote(name, safe="")
    payload = f"Synthetic Phase 2 fixture {nonce}".encode()
    object_url = (
        f"https://storage.googleapis.com/storage/v1/b/{settings.gcs_bucket_name}/o/{encoded_name}"
    )
    generation = None
    try:
        metadata = request_json(
            client,
            "POST",
            f"https://storage.googleapis.com/upload/storage/v1/b/{settings.gcs_bucket_name}/o",
            params={"uploadType": "media", "name": name, "ifGenerationMatch": "0"},
            content=payload,
            headers={"Content-Type": "text/plain"},
        )
        generation = metadata["generation"]
        response = client.get(object_url, params={"alt": "media", "generation": generation})
        require(response.status_code == 200 and response.content == payload, "GCS read mismatch")
    finally:
        if generation is not None:
            request_json(
                client,
                "DELETE",
                object_url,
                params={"ifGenerationMatch": generation},
            )
    require(client.get(object_url).status_code == 404, "GCS live fixture cleanup not confirmed")

    document_url = (
        f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)"
        f"/documents/_phase2_smoke/{nonce}"
    )
    fields = {"fixture": {"stringValue": nonce}, "synthetic": {"booleanValue": True}}
    update_time = None
    try:
        created = request_json(
            client,
            "POST",
            document_url.rsplit("/", 1)[0],
            params={"documentId": nonce},
            json={"fields": fields},
        )
        update_time = created["updateTime"]
        actual = request_json(client, "GET", document_url)
        require(actual.get("fields") == fields, "Firestore read mismatch")
    finally:
        if update_time is not None:
            request_json(
                client,
                "DELETE",
                document_url,
                params={"currentDocument.updateTime": update_time},
            )
    require(client.get(document_url).status_code == 404, "Firestore fixture cleanup not confirmed")
    return {"gcs_roundtrip_and_live_cleanup": True, "firestore_roundtrip_and_cleanup": True}


def embedding_smoke(settings: SetupSettings, client: httpx.Client) -> dict[str, Any]:
    billing = cloud_cli("billing", "projects", "describe", GEMINI_PROJECT, "--format=json")
    require(billing.get("billingEnabled") is False, "Gemini project must remain unbilled")
    headers = {"x-goog-api-key": settings.gemini_api_key.get_secret_value()}
    root = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}"
    body = {
        "requests": [
            {
                "model": f"models/{MODEL}",
                "content": {"parts": [{"text": text}]},
                "taskType": "RETRIEVAL_DOCUMENT",
                "outputDimensionality": 768,
            }
            for text in DOCUMENTS
        ]
    }
    documents = request_json(
        client, "POST", root + ":batchEmbedContents", headers=headers, json=body
    )
    require(len(documents.get("embeddings", [])) == 2, "Missing document embeddings")
    vectors = [normalize(item.get("values")) for item in documents["embeddings"]]
    query = request_json(
        client,
        "POST",
        root + ":embedContent",
        headers=headers,
        json={
            "content": {"parts": [{"text": QUERY}]},
            "taskType": "RETRIEVAL_QUERY",
            "outputDimensionality": 768,
        },
    )
    query_vector = normalize(query.get("embedding", {}).get("values"))
    VECTOR_CACHE.parent.mkdir(exist_ok=True)
    VECTOR_CACHE.write_text(
        json.dumps(
            {
                "model": MODEL,
                "documents": DOCUMENTS,
                "query": QUERY,
                "vectors": vectors,
                "query_vector": query_vector,
            }
        ),
        encoding="utf-8",
    )
    return {"requests": 2, "vectors": 3, "dimensions": 768, "finite_normalized": True}


def validate_free_model(model: dict[str, Any]) -> None:
    require(str(model.get("id", "")).endswith(":free"), "Explicit free model required")
    pricing = model.get("pricing", {})
    require(
        all(Decimal(str(pricing.get(field, "-1"))) == 0 for field in ("prompt", "completion")),
        "Model catalog does not confirm zero token pricing",
    )
    require(Decimal(str(pricing.get("request", "0"))) == 0, "Nonzero request pricing")


def openrouter_smoke(
    settings: SetupSettings,
    client: httpx.Client,
    model_id: str = CHAT_MODEL,
) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}"}
    root = "https://openrouter.ai/api/v1"
    before = request_json(client, "GET", root + "/key", headers=headers)["data"]
    catalog = request_json(
        client, "GET", root + "/models/user", params={"output_modalities": "all"}, headers=headers
    )["data"]
    models = {model["id"]: model for model in catalog}
    require(model_id in models, "Expected free chat model unavailable")
    validate_free_model(models[model_id])
    provider = {
        "allow_fallbacks": False,
        "require_parameters": True,
        "max_price": {"prompt": 0, "completion": 0},
    }
    body = {
        "model": model_id,
        "max_tokens": 64,
        "temperature": 0,
        "provider": provider,
        "reasoning": {"enabled": False},
        "messages": [{"role": "user", "content": "Reply only with PHASE2_OK."}],
        "stream": True,
    }
    chunks = 0
    content = ""
    finished = False
    with client.stream("POST", root + "/chat/completions", headers=headers, json=body) as response:
        if response.status_code != 200:
            response.read()
            category = "rate_limit" if response.status_code == 429 else "unclassified"
            try:
                message = str(response.json().get("error", {}).get("message", "")).lower()
                for token, label in (
                    ("data policy", "account_data_policy"),
                    ("privacy", "account_data_policy"),
                    ("parameters", "parameter_support"),
                    ("max_price", "price_cap"),
                    ("rate", "rate_limit"),
                    ("endpoints", "endpoint_availability"),
                ):
                    if token in message:
                        category = label
                        break
            except (ValueError, AttributeError):
                pass
            raise CheckError(f"OpenRouter streaming: HTTP {response.status_code}, {category}")
        for line in response.iter_lines():
            if not line.startswith("data:"):
                continue
            chunks += 1
            require(chunks <= 512, "Unexpected stream length")
            raw = line[5:].strip()
            if raw == "[DONE]":
                finished = True
                break
            event = json.loads(raw)
            require("error" not in event, "OpenRouter stream error")
            for choice in event.get("choices", []):
                content += choice.get("delta", {}).get("content") or ""
    require(finished and bool(content.strip()), "Empty or incomplete OpenRouter stream")
    for prompt in (
        "Rewrite as a standalone question: Where is Jakarta located? Output only the question.",
        "Summarize in one sentence: The user asked about Jakarta, a city in Indonesia.",
    ):
        result = request_json(
            client,
            "POST",
            root + "/chat/completions",
            headers=headers,
            json={
                "model": model_id,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 64,
                "temperature": 0,
                "provider": provider,
                "reasoning": {"enabled": False},
            },
        )
        require(bool(result["choices"][0]["message"].get("content")), "Empty completion")
        cost = result.get("usage", {}).get("cost")
        require(cost is None or Decimal(str(cost)) == 0, "Unexpected inference cost")
    after = request_json(client, "GET", root + "/key", headers=headers)["data"]
    return {
        "chat_model": model_id,
        "stream_complete": True,
        "rewrite_summary_nonempty": True,
        "inference_requests": 3,
        "daily_used_before": before.get("free_model_daily_requests", {}).get("used"),
        "daily_used_after": after.get("free_model_daily_requests", {}).get("used"),
    }


def rerank_smoke(settings: SetupSettings, client: httpx.Client) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}"}
    root = "https://openrouter.ai/api/v1"
    before = request_json(client, "GET", root + "/key", headers=headers)["data"]
    catalog = request_json(
        client, "GET", root + "/models/user", params={"output_modalities": "all"}, headers=headers
    )["data"]
    rerank_id = "nvidia/nemotron-3.5-rerank-8b:free"
    model = next((item for item in catalog if item["id"] == rerank_id), None)
    if model is None:
        raise CheckError("Expected free reranker unavailable")
    validate_free_model(model)
    provider = {"allow_fallbacks": False, "max_price": {"prompt": 0, "completion": 0}}
    rerank = request_json(
        client,
        "POST",
        root + "/rerank",
        headers=headers,
        json={
            "model": rerank_id,
            "query": QUERY,
            "documents": DOCUMENTS,
            "top_n": 2,
            "provider": provider,
        },
    )
    ranks = rerank.get("results", [])
    require(len(ranks) == 2, "Unexpected rerank result count")
    indices = [item.get("index") for item in ranks]
    require(set(indices) == {0, 1} and indices[0] == 0, "Invalid rerank index mapping")
    require(all(math.isfinite(item["relevance_score"]) for item in ranks), "Invalid rerank scores")
    after = request_json(client, "GET", root + "/key", headers=headers)["data"]
    return {
        "reranker": rerank_id,
        "rerank_indices_valid": True,
        "inference_requests": 1,
        "daily_used_before": before.get("free_model_daily_requests", {}).get("used"),
        "daily_used_after": after.get("free_model_daily_requests", {}).get("used"),
    }


def qdrant_smoke(settings: SetupSettings, client: httpx.Client) -> dict[str, bool]:
    from fastembed import SparseTextEmbedding

    cached = json.loads(VECTOR_CACHE.read_text(encoding="utf-8"))
    require(
        cached.get("model") == MODEL
        and cached.get("documents") == DOCUMENTS
        and cached.get("query") == QUERY,
        "Synthetic vector cache mismatch",
    )
    dense = [normalize(vector) for vector in cached["vectors"]]
    query_vector = normalize(cached["query_vector"])
    sparse_model = SparseTextEmbedding(
        model_name="Qdrant/bm25", cache_dir=".cache/fastembed", disable_stemmer=True
    )
    sparse = list(sparse_model.embed(DOCUMENTS))
    sparse_query = next(iter(sparse_model.query_embed(QUERY)))
    sparse_vectors = [sparse_payload(item) for item in sparse]
    query_sparse = sparse_payload(sparse_query)
    require(len(query_sparse["indices"]) > 0, "Empty BM25 query")
    headers = {"api-key": settings.qdrant_api_key.get_secret_value()}
    name = "phase2_smoke_" + uuid4().hex
    root = settings.qdrant_url + "/collections/" + name
    require(client.get(root, headers=headers).status_code == 404, "Collection name collision")
    created = False
    try:
        request_json(
            client,
            "PUT",
            root,
            headers=headers,
            json={
                "vectors": {"dense": {"size": 768, "distance": "Cosine"}},
                "sparse_vectors": {"bm25": {"modifier": "idf"}},
            },
        )
        created = True
        for field in ("owner_id", "document_id", "version_id"):
            request_json(
                client,
                "PUT",
                root + "/index",
                headers=headers,
                params={"wait": "true"},
                json={"field_name": field, "field_schema": "keyword"},
            )
        points = [
            {
                "id": index + 1,
                "vector": {"dense": dense[index % 2], "bm25": sparse_vectors[index % 2]},
                "payload": {
                    "owner_id": "owner-b" if index == 2 else "owner-a",
                    "document_id": "synthetic-doc",
                    "version_id": "v1" if index < 3 else "obsolete-v0",
                },
            }
            for index in range(4)
        ]
        request_json(
            client,
            "PUT",
            root + "/points",
            headers=headers,
            params={"wait": "true"},
            json={"points": points},
        )
        owner_filter = {
            "must": [
                {"key": "owner_id", "match": {"value": "owner-a"}},
                {"key": "document_id", "match": {"value": "synthetic-doc"}},
                {"key": "version_id", "match": {"value": "v1"}},
            ]
        }
        prefetch = [
            {"query": query_vector, "using": "dense", "filter": owner_filter, "limit": 3},
            {"query": query_sparse, "using": "bm25", "filter": owner_filter, "limit": 3},
        ]
        for query in (
            {"query": query_vector, "using": "dense"},
            {"query": query_sparse, "using": "bm25"},
            {"prefetch": prefetch, "query": {"fusion": "rrf"}},
        ):
            result = request_json(
                client,
                "POST",
                root + "/points/query",
                headers=headers,
                json={
                    **query,
                    "filter": owner_filter,
                    "limit": 3,
                    "with_payload": False,
                    "with_vector": False,
                },
            )
            hits = result["result"]["points"]
            require(bool(hits) and hits[0]["id"] == 1, "Unexpected retrieval result")
            require(all(hit["id"] in (1, 2) for hit in hits), "Cross-owner result")
        config = request_json(client, "GET", root, headers=headers)
        require(
            config["result"]["config"]["params"]["sparse_vectors"]["bm25"]["modifier"] == "idf",
            "BM25 IDF modifier mismatch",
        )
    finally:
        if created:
            request_json(client, "DELETE", root, headers=headers)
    require(
        client.get(root, headers=headers).status_code == 404,
        "Test collection cleanup not confirmed",
    )
    return {
        "dense_query": True,
        "bm25_query": True,
        "rrf_query": True,
        "owner_version_filters": True,
        "idf_once": True,
        "test_collection_deleted": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gcp", action="store_true")
    parser.add_argument("--embeddings", action="store_true")
    parser.add_argument("--openrouter", action="store_true")
    parser.add_argument("--rerank", action="store_true")
    parser.add_argument(
        "--chat-model",
        choices=(
            "google/gemma-4-26b-a4b-it:free",
            "google/gemma-4-31b-it:free",
            "nvidia/nemotron-3.5-super-vl:free",
        ),
        default=CHAT_MODEL,
    )
    parser.add_argument("--qdrant", action="store_true")
    args = parser.parse_args()
    try:
        require(
            any((args.gcp, args.embeddings, args.openrouter, args.rerank, args.qdrant)),
            "Select an explicit smoke-check scope",
        )
        settings = SetupSettings()  # type: ignore[call-arg]
        load_settings()  # Runtime must stay mock-only even during host-side smoke checks.
        with httpx.Client(timeout=45, follow_redirects=False, trust_env=False) as client:
            if args.gcp:
                token = adc_token()
                with httpx.Client(
                    headers={
                        "Authorization": f"Bearer {token.get_secret_value()}",
                        "x-goog-user-project": PROJECT,
                    },
                    timeout=20,
                    follow_redirects=False,
                    trust_env=False,
                ) as gcp:
                    print(json.dumps({"gcp": gcp_smoke(settings, gcp)}), flush=True)
            if args.embeddings:
                print(json.dumps({"gemini": embedding_smoke(settings, client)}), flush=True)
            if args.rerank:
                print(json.dumps({"rerank": rerank_smoke(settings, client)}), flush=True)
            if args.openrouter:
                print(
                    json.dumps({"openrouter": openrouter_smoke(settings, client, args.chat_model)}),
                    flush=True,
                )
            if args.qdrant:
                print(json.dumps({"qdrant": qdrant_smoke(settings, client)}), flush=True)
        return 0
    except CheckError as error:
        print(str(error), file=sys.stderr)
    except Exception as error:
        print(
            f"Smoke check failed ({type(error).__name__}); credential/response details suppressed.",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
