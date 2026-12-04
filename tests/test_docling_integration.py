"""Opt-in local CPU tests; still mock AI and never a provider call."""

import os
from pathlib import Path

import pytest

from shared.documents import Documents
from shared.index import MockEncoder, SQLiteIndex
from shared.lifecycle import SQLiteRepository
from shared.pipeline import pipeline_fingerprint
from shared.storage import FileStorage
from shared.uploads import MIMES
from worker.ingestion import Ingestion
from worker.parsing import DoclingParser

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(
    os.getenv("RUN_DOCLING_TESTS") != "1", reason="opt-in CPU parser/model cache test"
)
@pytest.mark.parametrize(
    "name,ocr",
    [
        ("geography.pdf", "off"),
        ("geography.docx", "off"),
        ("geography.pptx", "off"),
        ("scanned.pdf", "auto"),
        ("scanned.pdf", "force"),
    ],
)
def test_real_docling_to_ready(tmp_path: Path, name: str, ocr: str) -> None:
    docs = Documents(
        SQLiteRepository(tmp_path / "state.sqlite"),
        FileStorage(tmp_path / "objects"),
        pipeline_fingerprint(),
    )
    result = docs.upload(
        "synthetic-owner",
        name,
        MIMES[Path(name).suffix],
        (ROOT / "tests/fixtures" / name).read_bytes(),
        ocr,
        "fixture",
    )
    index = SQLiteIndex(tmp_path / "index.sqlite")
    worker = Ingestion(docs, DoclingParser(ROOT / ".cache"), MockEncoder(), index)
    worker.process("synthetic-owner", result["job_id"])
    job = docs.job("synthetic-owner", result["job_id"])
    assert job["state"] == "SUCCEEDED", job
    assert (
        docs.get("synthetic-owner", result["document_id"])["active_version_id"]
        == result["version_id"]
    )
    assert index.ids("synthetic-owner", result["document_id"], result["version_id"])
