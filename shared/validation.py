"""Keep adversarial PDF/ZIP parsing outside the API process."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from shared.lifecycle import Problem


def validate_isolated(name: str, mime: str, data: bytes) -> dict[str, Any]:
    cache = Path(".cache").resolve()
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache, prefix="validate-") as folder:
        root = Path(folder)
        (root / "input").write_bytes(data)
        (root / "request.json").write_text(json.dumps([name, mime]), encoding="utf-8")
        try:
            result = subprocess.run(
                [sys.executable, "-m", "shared.validation", str(root)],
                timeout=20,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise Problem("VALIDATION_TIMEOUT", 422) from None
        if result.returncode or not (root / "result.json").exists():
            raise Problem("MALFORMED_FILE", 422)
        response: dict[str, Any] = json.loads((root / "result.json").read_text(encoding="utf-8"))
        if "error" in response:
            raise Problem(response["error"], response["status"])
        return response


def main() -> None:
    import logging

    from shared.uploads import validate_file

    logging.disable(logging.CRITICAL)
    if sys.platform != "win32":
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (512 * 1024**2, 512 * 1024**2))
        resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
    root = Path(sys.argv[1])
    name, mime = json.loads((root / "request.json").read_text(encoding="utf-8"))
    try:
        response = validate_file(name, mime, (root / "input").read_bytes())
    except Problem as error:
        response = {"error": error.code, "status": error.status}
    (root / "result.json").write_text(json.dumps(response), encoding="utf-8")


if __name__ == "__main__":
    main()
