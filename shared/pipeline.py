"""Lightweight manifest settings, importable without Docling in the API image."""

import hashlib
import json

OCR_WEIGHTS: dict[str, str] = {
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "ind": "69786901da87ab8766c1ea7fbb10b28f2110c14da3f6c8f2735df131fba95d88",
}

PIPELINE = {
    "schema": 1,
    "docling": "2.155.0",
    "docling_core": "2.109.0",
    "chunker": "HybridChunker",
    "tokenizer": "utf8-byte-v1",
    "chunk_max_tokens": 512,
    "context_max_bytes": 1800,
    "max_chunks": 2000,
    "ocr": "tesseract-cli-eng-ind",
    "tesseract_version": "5.5.0",
    "ocr_weights": OCR_WEIGHTS,
    "device": "cpu",
    "threads": 2,
    "dense": "mock-sha256-v1",
    "dimensions": 768,
    "normalization": "l2",
    "sparse": "mock-terms-v1",
    "real_sparse": {
        "model": "Qdrant/bm25",
        "fastembed": "0.9.1",
        "disable_stemmer": True,
        "stopwords": [],
        "k": 1.2,
        "b": 0.75,
        "avg_len": 256,
        "idf": "qdrant-once",
    },
    "layout": "docling-project/docling-layout-heron",
    "layout_revision": "8f39ad3c0b4c58e9c2d2c84a38465abf757272d8",
    "tableformer_revision": "fc0f2d45e2218ea24bce5045f58a389aed16dc23",
    "tables": "tableformer-accurate",
}


def pipeline_fingerprint(settings: dict[str, object] | None = None) -> str:
    return hashlib.sha256(json.dumps(settings or PIPELINE, sort_keys=True).encode()).hexdigest()


REAL_PIPELINE = dict(
    PIPELINE,
    dense="gemini-embedding-001",
    sparse="Qdrant/bm25",
    document_task="RETRIEVAL_DOCUMENT",
    query_task="RETRIEVAL_QUERY",
    token_counter="Gemini-countTokens-max1800",
)
