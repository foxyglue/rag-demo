"""Opt-in public model download, not inference; runtime parsing stays offline."""

import hashlib
import json
import os
from pathlib import Path

MODELS = {
    "docling-project/docling-layout-heron": "8f39ad3c0b4c58e9c2d2c84a38465abf757272d8",
    "docling-project/docling-models": "fc0f2d45e2218ea24bce5045f58a389aed16dc23",
}


def main() -> None:
    root = Path(".cache").resolve()
    os.environ["HF_HOME"] = str(root / "huggingface")
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    from huggingface_hub import snapshot_download

    manifest = {}
    for repo, revision in MODELS.items():
        folder = root / "models" / repo.replace("/", "--")
        snapshot_download(
            repo,
            revision=revision,
            local_dir=folder,
            token=False,
            allow_patterns=[
                "*.json",
                "*.safetensors",
                "README.md",
                "LICENSE*",
                "model_artifacts/tableformer/accurate/*",
            ],
        )
        manifest[repo] = {
            "revision": revision,
            "files": {
                str(path.relative_to(folder)).replace("\\", "/"): hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()
                for path in sorted(folder.rglob("*"))
                if path.is_file() and ".cache" not in path.relative_to(folder).parts
            },
        }
    target = root / "models" / "manifest.json"
    target.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("Pinned Docling CPU models cached; no inference performed.")


if __name__ == "__main__":
    main()
