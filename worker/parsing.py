"""CPU conversion in a bounded child process; no document text on stdout/stderr."""

import hashlib
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from shared.lifecycle import Problem
from shared.pipeline import OCR_WEIGHTS, PIPELINE
from shared.uploads import validate_file


class DoclingParser:
    def __init__(self, cache: Path = Path(".cache"), timeout: int = 270):
        self.cache, self.timeout = cache.resolve(), timeout

    def parse(self, data: bytes, version: dict[str, Any]) -> dict[str, Any]:
        self.cache.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.cache, prefix="parse-") as folder:
            root = Path(folder)
            source = root / ("source" + version["extension"])
            output = root / "result.json"
            source.write_bytes(data)
            env = dict(
                os.environ,
                HF_HOME=str(self.cache / "huggingface"),
                HF_HUB_OFFLINE="1",
                TRANSFORMERS_OFFLINE="1",
                OMP_NUM_THREADS="2",
                TOKENIZERS_PARALLELISM="false",
            )
            try:
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "worker.parsing",
                        str(source),
                        str(output),
                        version["ocr_mode"],
                        str(self.cache / "models"),
                    ],
                    timeout=self.timeout,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    env=env,
                    check=False,
                )
                if result.returncode != 0 or not output.exists():
                    raise Problem("PARSING_FAILED", 422)
                if output.stat().st_size > 32 * 1024**2:
                    raise Problem("ARTIFACT_LIMIT", 422)
                parsed: dict[str, Any] = json.loads(output.read_text(encoding="utf-8"))
                if "error" in parsed:
                    raise Problem(
                        parsed["error"], parsed.get("status", 422), parsed.get("retryable", False)
                    )
                return parsed
            except subprocess.TimeoutExpired:
                raise Problem("PARSING_TIMEOUT", 422) from None


def convert(source: Path, ocr: str, models: Path) -> dict[str, Any]:
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import ConversionStatus, InputFormat
    from docling.datamodel.pipeline_options import (
        OcrMode,
        PdfPipelineOptions,
        TesseractCliOcrOptions,
    )
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling_core.transforms.chunker.doc_chunk import DocChunk
    from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
    from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer

    for package, field in (("docling", "docling"), ("docling-core", "docling_core")):
        if importlib.metadata.version(package) != PIPELINE[field]:
            raise Problem("PIPELINE_VERSION_MISMATCH", 503)
    if source.suffix == ".pdf":
        verify_models(models)
        if ocr != "off":
            verify_ocr()
    info = validate_file(
        source.name,
        {
            ".pdf": "application/pdf",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        }[source.suffix],
        source.read_bytes(),
    )
    options = PdfPipelineOptions(
        artifacts_path=models,
        document_timeout=240,
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU, num_threads=2),
        do_ocr=ocr != "off",
        enable_remote_services=False,
        allow_external_plugins=False,
        ocr_options=TesseractCliOcrOptions(
            lang=["eng", "ind"],
            mode=OcrMode.FULL_PAGE if ocr == "force" else OcrMode.DEFAULT,
        ),
    )
    converter = DocumentConverter(
        allowed_formats=[InputFormat.PDF, InputFormat.DOCX, InputFormat.PPTX],
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)},
    )
    result = converter.convert(
        source,
        max_num_pages=50,
        max_file_size=20 * 1024**2,
        max_zip_member_count=1000,
        max_zip_expanded_size=64 * 1024**2,
    )
    if result.status != ConversionStatus.SUCCESS:
        raise Problem("PARSING_FAILED", 422)

    class ByteTokenizer(BaseTokenizer):
        def count_tokens(self, text: str) -> int:
            return len(text.encode("utf-8"))

        def get_max_tokens(self) -> int:
            return 512

        def get_tokenizer(self) -> Any:
            return self.count_tokens

    chunker = HybridChunker(tokenizer=ByteTokenizer())
    chunks: list[dict[str, Any]] = []
    for base_chunk in chunker.chunk(dl_doc=result.document):
        chunk = DocChunk.model_validate(base_chunk.model_dump())
        text = chunker.contextualize(chunk=chunk)
        if not text.strip():
            continue
        if len(text.encode()) > 1800 or len(chunks) >= 2000:
            raise Problem("CHUNK_LIMIT", 422)
        items = chunk.meta.doc_items
        pages = sorted({p.page_no for item in items for p in item.prov})
        # Word's logical layout cannot establish stable rendered page numbers.
        if source.suffix == ".docx":
            pages = []
        if pages and (pages[0] < 1 or info["page_count"] is None or pages[-1] > info["page_count"]):
            raise Problem("INVALID_PROVENANCE", 422)
        chunks.append(
            {
                "raw_text": chunk.text,
                "contextualized_text": text,
                "heading_path": chunk.meta.headings or [],
                "page_numbers": pages or None,
                "source_item_refs": [item.self_ref for item in items],
                "content_type": "text",
                "token_count": len(text.encode()),
                "token_count_kind": "utf8-byte-upper-estimate",
            }
        )
    if not chunks:
        raise Problem("EMPTY_CONTENT", 422)
    return {
        "docling": result.document.export_to_dict(),
        "chunks": chunks,
        "page_count": info["page_count"],
        "ocr": {
            "requested": ocr,
            "engine": "tesseract-cli" if source.suffix == ".pdf" and ocr != "off" else None,
            "languages": ["eng", "ind"],
            "semantic_image_analysis": False,
        },
    }


def verify_models(models: Path) -> None:
    try:
        manifest = json.loads((models / "manifest.json").read_text(encoding="utf-8"))
        expected = {
            "docling-project/docling-layout-heron": PIPELINE["layout_revision"],
            "docling-project/docling-models": PIPELINE["tableformer_revision"],
        }
        for repo, revision in expected.items():
            record = manifest[repo]
            if record["revision"] != revision or not record["files"]:
                raise ValueError
            folder = (models / repo.replace("/", "--")).resolve()
            for name, checksum in record["files"].items():
                path = (folder / name).resolve()
                if not path.is_relative_to(folder):
                    raise ValueError
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
                        raise ValueError
    except Exception:
        raise Problem("MODEL_CACHE_MISSING_OR_CHANGED", 503, True) from None


def verify_ocr() -> None:
    try:
        binary = shutil.which("tesseract")
        if not binary:
            raise ValueError
        version = subprocess.check_output(
            [binary, "--version"], timeout=10, stderr=subprocess.DEVNULL
        )
        if version.decode().splitlines()[0] != "tesseract " + str(PIPELINE["tesseract_version"]):
            raise ValueError
        default = (
            Path(binary).parent / "tessdata"
            if sys.platform == "win32"
            else Path("/usr/share/tesseract-ocr/5/tessdata")
        )
        root = Path(os.environ.get("TESSDATA_PREFIX", str(default)))
        for language, checksum in OCR_WEIGHTS.items():
            with (root / (language + ".traineddata")).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
                    raise ValueError
    except Exception:
        raise Problem("OCR_BASELINE_MISMATCH", 503, True) from None


def main() -> None:
    import logging
    import warnings

    logging.disable(logging.CRITICAL)
    warnings.filterwarnings("ignore")
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_CPU, (260, 260))
        resource.setrlimit(resource.RLIMIT_AS, (8 * 1024**3, 8 * 1024**3))
    source, output, ocr, models = sys.argv[1:]
    try:
        result = convert(Path(source), ocr, Path(models))
    except Problem as error:
        result = {"error": error.code, "status": error.status, "retryable": error.retryable}
    except Exception:
        result = {"error": "PARSING_FAILED"}
    Path(output).write_text(json.dumps(result, ensure_ascii=True), encoding="utf-8")


if __name__ == "__main__":
    main()
