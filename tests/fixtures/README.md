# Synthetic fixtures

Created from original, non-private Indonesian/English geography sentences by
`scripts/make_fixtures.py` on 2026-12-01. The document content and generated files
are dedicated to the public domain under CC0-1.0. No user documents, model output,
or secrets are included. `manifest.json` records exact SHA-256 hashes.

PDF uses the standard Helvetica name without embedding a font. The scanned PDF
contains a raster of the same synthetic text rendered with Pillow's bundled Aileron
font (SIL Open Font License); no font program is embedded. DOCX/PPTX use
the installed python-docx/python-pptx default templates. The generator normalizes
ZIP timestamps; generated fixture hashes are authoritative for this check-in.

Malformed, encrypted, excessive-page and adversarial archives are constructed in
tests from these fixtures; generated variants stay in pytest's ignored cache.
