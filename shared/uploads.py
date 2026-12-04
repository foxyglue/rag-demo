import io
import re
import zipfile
from pathlib import PurePosixPath
from typing import Any

from defusedxml import ElementTree  # type: ignore[import-untyped]
from pypdf import PdfReader

from shared.lifecycle import Problem

MIMES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}


def validate_file(name: str, mime: str, data: bytes, max_pages: int = 50) -> dict[str, Any]:
    if (
        not name
        or len(name) > 180
        or name.strip() != name
        or any(ord(char) < 32 or char in '/\\:"<>|?*' for char in name)
        or name.endswith(".")
        or name in (".", "..")
    ):
        raise Problem("INVALID_FILENAME", 422)
    extension = PurePosixPath(name).suffix.lower()
    if extension not in MIMES or mime != MIMES[extension]:
        raise Problem("UNSUPPORTED_FORMAT", 422)
    pages: int | None = None
    try:
        if extension == ".pdf":
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
                raise ValueError
            reader = PdfReader(io.BytesIO(data), strict=True)
            if reader.is_encrypted:
                raise Problem("ENCRYPTED_FILE", 422)
            pages = len(reader.pages)
            if pages == 0 or any(
                float(page.mediabox.width) * float(page.mediabox.height) > 20_000_000
                for page in reader.pages
            ):
                raise ValueError
        else:
            if not data.startswith(b"PK\x03\x04"):
                raise ValueError
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = archive.infolist()
                if len(entries) > 1000 or sum(e.file_size for e in entries) > 64 * 1024**2:
                    raise Problem("ARCHIVE_LIMIT", 413)
                names = [e.filename for e in entries]
                if len(names) != len(set(names)):
                    raise ValueError
                for entry in entries:
                    path = PurePosixPath(entry.filename)
                    if (
                        path.is_absolute()
                        or ".." in path.parts
                        or "\\" in entry.filename
                        or ":" in entry.filename
                        or entry.flag_bits & 1
                        or entry.file_size > max(entry.compress_size, 1) * 100
                        or (entry.external_attr >> 16) & 0o170000 == 0o120000
                        or any(part in ("embeddings", "activeX") for part in path.parts)
                        or entry.filename.endswith("vbaProject.bin")
                    ):
                        raise Problem("UNSAFE_ARCHIVE", 422)
                    if entry.filename.endswith((".xml", ".rels")):
                        xml = archive.read(entry)
                        root = ElementTree.fromstring(xml)
                        if any(node.attrib.get("TargetMode") == "External" for node in root.iter()):
                            raise Problem("EXTERNAL_RELATIONSHIP", 422)
                required = "word/document.xml" if extension == ".docx" else "ppt/presentation.xml"
                if required not in names or "[Content_Types].xml" not in names:
                    raise ValueError
                if extension == ".pptx":
                    root = ElementTree.fromstring(archive.read(required))
                    pages = len(root.findall(".//{*}sldId"))
                    slide_files = sum(
                        bool(re.fullmatch(r"ppt/slides/slide\d+\.xml", n)) for n in names
                    )
                    if pages == 0 or pages != slide_files:
                        raise ValueError
    except Problem:
        raise
    except Exception:
        raise Problem("MALFORMED_FILE", 422) from None
    if pages is not None and pages > max_pages:
        raise Problem("PAGE_LIMIT", 413)
    return {"original_name": name, "mime": mime, "extension": extension, "page_count": pages}
