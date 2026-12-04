"""Default checks cannot use cloud/AI network accidentally."""

from typing import Any

import pytest
import requests


@pytest.fixture(autouse=True)
def no_live_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Real HTTP disabled in automated tests; use a test double")

    monkeypatch.setattr(requests.Session, "request", blocked)
