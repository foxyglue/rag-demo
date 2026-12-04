"""Local dispatch/reconciliation CLI. No cloud task delivery endpoint in Phase 3."""

import argparse
import time
from pathlib import Path

from shared.config import load_settings
from shared.documents import Documents
from shared.index import MockEncoder, SQLiteIndex
from shared.lifecycle import SQLiteRepository
from shared.pipeline import pipeline_fingerprint
from shared.storage import FileStorage
from worker.ingestion import Ingestion, LocalQueue
from worker.parsing import DoclingParser


def build_worker() -> Ingestion:
    settings = load_settings()
    root = settings.runtime_dir
    documents = Documents(
        SQLiteRepository(root / "metadata.sqlite"),
        FileStorage(root / "objects"),
        pipeline_fingerprint(),
        settings=settings,
    )
    return Ingestion(
        documents,
        DoclingParser(Path(".cache")),
        MockEncoder(),
        SQLiteIndex(root / "index-mock.sqlite"),
    )


def scan(worker: Ingestion, hints: LocalQueue) -> None:
    for uid in worker.repo.owners():
        for job_id in worker.recover(uid):
            if not hints.enqueue(uid, job_id):
                break
        while not hints.items.empty():
            owner, job_id = hints.items.get_nowait()
            worker.process(owner, job_id)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loop", action="store_true", help="Poll until stopped; default one scan")
    args = parser.parse_args()
    worker, hints = build_worker(), LocalQueue()
    while True:
        scan(worker, hints)
        if not args.loop:
            break
        time.sleep(2)


if __name__ == "__main__":
    main()
