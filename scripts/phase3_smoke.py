"""Offline worker-image acceptance, run with synthetic /fixtures and --network none."""

import json
import sqlite3
import tempfile
import time
from pathlib import Path

from shared.documents import Documents
from shared.index import MockEncoder, SQLiteIndex
from shared.lifecycle import SQLiteRepository
from shared.pipeline import pipeline_fingerprint
from shared.storage import FileStorage
from shared.uploads import MIMES
from worker.ingestion import Ingestion
from worker.parsing import DoclingParser


def main() -> None:
    with tempfile.TemporaryDirectory(dir=".cache", prefix="smoke-") as folder:
        root = Path(folder)
        docs = Documents(
            SQLiteRepository(root / "state.sqlite"),
            FileStorage(root / "objects"),
            pipeline_fingerprint(),
        )
        index = SQLiteIndex(root / "index.sqlite")
        worker = Ingestion(docs, DoclingParser(Path(".cache")), MockEncoder(), index)
        for name, ocr in (
            ("geography.pdf", "off"),
            ("geography.docx", "off"),
            ("geography.pptx", "off"),
            ("scanned.pdf", "auto"),
            ("scanned.pdf", "force"),
        ):
            started = time.monotonic()
            result = docs.upload(
                "synthetic-smoke",
                name,
                MIMES[Path(name).suffix],
                (Path("/fixtures") / name).read_bytes(),
                ocr,
                name + ocr,
            )
            worker.process("synthetic-smoke", result["job_id"])
            job = docs.job("synthetic-smoke", result["job_id"])
            assert job["state"] == "SUCCEEDED", (name, ocr, job["last_error"])
            with sqlite3.connect(index.path) as db:
                points = [
                    json.loads(row[0])["payload"]
                    for row in db.execute(
                        "SELECT body FROM points WHERE version=?", (result["version_id"],)
                    )
                ]
            assert points and any("jakarta" in p["raw_text"].lower() for p in points)
            for point in points:
                assert point["source_item_refs"] and point["contextualized_text"].strip()
                assert len(point["contextualized_text"].encode()) <= 1800
                if name.endswith("docx"):
                    assert point["page_numbers"] is None
                else:
                    assert point["page_numbers"] in (None, [1])
            print(
                json.dumps(
                    {
                        "fixture": name,
                        "ocr": ocr,
                        "state": "READY",
                        "chunks": len(points),
                        "seconds": round(time.monotonic() - started, 2),
                    }
                ),
                flush=True,
            )
        deleted = docs.delete("synthetic-smoke", result["document_id"], "cleanup")
        worker.process("synthetic-smoke", deleted["job_id"])
        assert docs.get("synthetic-smoke", result["document_id"])["lifecycle_state"] == "DELETED"
        assert not index.ids("synthetic-smoke", result["document_id"], result["version_id"])
        print("Offline CPU acceptance passed; temporary synthetic runtime removed.")


if __name__ == "__main__":
    main()
