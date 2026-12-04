import hashlib
import os
import tempfile
from pathlib import Path
from typing import Any, Protocol

from shared.lifecycle import Problem


class ObjectStorage(Protocol):
    def put(self, key: str, data: bytes) -> str: ...
    def get(self, key: str) -> bytes: ...
    def delete_prefix(self, prefix: str) -> None: ...


class FileStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        if os.name == "nt" and not str(self.root).startswith("\\\\?\\"):
            self.root = Path("\\\\?\\" + str(self.root))
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key: str) -> Path:
        target = (self.root / key).resolve()
        if not target.is_relative_to(self.root) or target == self.root or "\\" in key:
            raise Problem("INVALID_STORAGE_KEY", 400)
        return target

    def put(self, key: str, data: bytes) -> str:
        target = self.path(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        handle, name = tempfile.mkstemp(dir=target.parent)
        try:
            with os.fdopen(handle, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                if os.name == "nt":
                    os.rename(
                        name, target
                    )  # Windows rename is atomic and refuses an existing target.
                else:
                    os.link(name, target)
            except FileExistsError:
                if target.read_bytes() != data:
                    raise Problem("IMMUTABLE_OBJECT_CONFLICT") from None
        finally:
            Path(name).unlink(missing_ok=True)
        return hashlib.sha256(data).hexdigest()

    def get(self, key: str) -> bytes:
        try:
            return self.path(key).read_bytes()
        except FileNotFoundError:
            raise Problem("SOURCE_MISSING", 503, True) from None

    def delete_prefix(self, prefix: str) -> None:
        target = self.path(prefix)
        if target.exists():
            # Preserve generated version directories for racing writers.
            for path in target.rglob("*"):
                if path.is_file() and path.resolve().is_relative_to(target):
                    path.unlink(missing_ok=True)


class GCSStorage:
    def __init__(self, bucket: Any):
        self.bucket = bucket

    def put(self, key: str, data: bytes) -> str:
        from google.api_core.exceptions import PreconditionFailed

        blob = self.bucket.blob(key)
        try:
            blob.upload_from_string(data, if_generation_match=0, timeout=30)
        except PreconditionFailed:
            if blob.download_as_bytes(timeout=30) != data:
                raise Problem("IMMUTABLE_OBJECT_CONFLICT") from None
        return str(blob.generation)

    def get(self, key: str) -> bytes:
        return bytes(self.bucket.blob(key).download_as_bytes(timeout=30))

    def delete_prefix(self, prefix: str) -> None:
        from google.api_core.exceptions import NotFound

        if not prefix.endswith("/"):
            prefix += "/"
        for blob in self.bucket.list_blobs(prefix=prefix, timeout=30):
            try:
                blob.delete(if_generation_match=blob.generation, timeout=30)
            except NotFound:
                pass
