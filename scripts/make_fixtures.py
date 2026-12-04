"""Generate only new, synthetic CC0 fixtures; no downloads or private inputs."""

import datetime
import io
import json
import zipfile
import zlib
from pathlib import Path
from typing import Any


def stable_zip(data: bytes) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(output, "w") as target:
        for name in sorted(source.namelist()):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, source.read(name))
    return output.getvalue()


def fixtures() -> dict[str, bytes]:
    from docx import Document
    from PIL import Image, ImageDraw, ImageFont
    from pptx import Presentation
    from pypdf import PdfWriter
    from pypdf.generic import (
        ArrayObject,
        DecodedStreamObject,
        DictionaryObject,
        NameObject,
        NumberObject,
    )

    result = {}
    doc = Document()
    doc.add_heading("Synthetic geography", 1)
    doc.add_paragraph("Jakarta adalah ibu kota Indonesia. This is synthetic test evidence.")
    doc.core_properties.author = "rag-demo synthetic fixtures"
    doc.core_properties.created = datetime.datetime(2026, 1, 1)
    doc.core_properties.modified = datetime.datetime(2026, 1, 1)
    buffer = io.BytesIO()
    doc.save(buffer)
    result["geography.docx"] = stable_zip(buffer.getvalue())
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[1])
    slide.shapes.title.text = "Synthetic geography"
    slide.placeholders[1].text = "Jakarta adalah ibu kota Indonesia. Paris is in France."
    presentation.core_properties.author = "rag-demo synthetic fixtures"
    presentation.core_properties.created = datetime.datetime(2026, 1, 1)
    presentation.core_properties.modified = datetime.datetime(2026, 1, 1)
    buffer = io.BytesIO()
    presentation.save(buffer)
    result["geography.pptx"] = stable_zip(buffer.getvalue())

    def pdf(scanned: bool = False) -> bytes:
        writer = PdfWriter()
        page = writer.add_blank_page(width=612, height=792)
        stream = DecodedStreamObject()
        if scanned:
            image = Image.new("RGB", (1224, 1584), "white")
            draw = ImageDraw.Draw(image)
            font = ImageFont.load_default(size=32)
            draw.text((100, 160), "Synthetic geography", fill="black", font=font)
            draw.text((100, 240), "Jakarta adalah ibu kota Indonesia.", fill="black", font=font)
            xobject = DecodedStreamObject()
            xobject.set_data(zlib.compress(image.tobytes()))
            xobject.update(
                {
                    NameObject("/Type"): NameObject("/XObject"),
                    NameObject("/Subtype"): NameObject("/Image"),
                    NameObject("/Width"): NumberObject(image.width),
                    NameObject("/Height"): NumberObject(image.height),
                    NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
                    NameObject("/BitsPerComponent"): NumberObject(8),
                    NameObject("/Filter"): NameObject("/FlateDecode"),
                }
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {
                    NameObject("/XObject"): DictionaryObject(
                        {NameObject("/Im0"): writer._add_object(xobject)}
                    )
                }
            )
            stream.set_data(b"q 612 0 0 792 0 0 cm /Im0 Do Q")
        else:
            font_obj = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {
                    NameObject("/Font"): DictionaryObject(
                        {NameObject("/F1"): writer._add_object(font_obj)}
                    )
                }
            )
            stream.set_data(
                b"BT /F1 18 Tf 72 720 Td (Synthetic geography) Tj "
                b"0 -36 Td /F1 12 Tf (Jakarta adalah ibu kota Indonesia.) Tj ET"
            )
        page[NameObject("/Contents")] = writer._add_object(stream)
        page[NameObject("/MediaBox")] = ArrayObject([NumberObject(x) for x in (0, 0, 612, 792)])
        out = io.BytesIO()
        writer.write(out)
        return out.getvalue()

    result["geography.pdf"] = pdf()
    result["scanned.pdf"] = pdf(True)
    return result


def main() -> None:
    import hashlib

    root = Path("tests/fixtures")
    root.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {}
    for name, data in fixtures().items():
        target = root / name
        if target.exists():
            raise RuntimeError("Refusing to overwrite an existing fixture")
        target.write_bytes(data)
        manifest[name] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
            "license": "CC0-1.0",
            "source": "scripts/make_fixtures.py",
        }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
