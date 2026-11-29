from pathlib import Path

import httpx2 as httpx
import pytest
from pydantic import SecretStr

from scripts.check_openrouter import KEY_URL, check_key, main


def test_key_check_uses_only_metadata_get_and_projects_safe_fields() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert str(request.url) == KEY_URL
        assert request.headers["Authorization"] == "Bearer synthetic-test-key"
        return httpx.Response(
            200,
            json={
                "data": {
                    "is_free_tier": False,
                    "limit": None,
                    "usage_daily": 0,
                    "free_model_daily_requests": {"used": 2, "limit": 1000, "remaining": 998},
                    "label": "synthetic-private-label",
                    "unexpected_secret": "synthetic-sensitive-value",
                }
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        data = check_key(client, SecretStr("synthetic-test-key"))
    assert data.free_model_daily_requests is not None
    assert data.free_model_daily_requests.limit == 1000
    assert "synthetic" not in data.model_dump_json()
    assert "label" not in data.model_dump()


def test_missing_daily_counter_is_unknown_not_assumed() -> None:
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"data": {"is_free_tier": False}})
        )
    ) as client:
        assert check_key(client, SecretStr("synthetic-test-key")).free_model_daily_requests is None


def test_missing_key_does_not_make_a_request() -> None:
    def unexpected_request(request: httpx.Request) -> httpx.Response:
        pytest.fail("A missing key must not make a network request")

    with httpx.Client(transport=httpx.MockTransport(unexpected_request)) as client:
        with pytest.raises(ValueError, match="Set OPENROUTER_API_KEY"):
            check_key(client, SecretStr(""))


@pytest.mark.parametrize(
    "response_kind", ["http_error", "invalid_json", "invalid_schema", "redirect", "connection"]
)
def test_cli_errors_do_not_echo_provider_body_or_key(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    response_kind: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENROUTER_API_KEY", "synthetic-test-key")
    monkeypatch.delenv("OPENROUTER_BASE_URL", raising=False)
    real_client = httpx.Client

    def handler(request: httpx.Request) -> httpx.Response:
        if response_kind == "connection":
            raise httpx.ConnectError("synthetic-sensitive-provider-body", request=request)
        if response_kind == "http_error":
            return httpx.Response(401, text="synthetic-sensitive-provider-body")
        if response_kind == "redirect":
            return httpx.Response(302, headers={"Location": "https://example.invalid/secret"})
        if response_kind == "invalid_json":
            return httpx.Response(200, text="synthetic-sensitive-provider-body")
        return httpx.Response(200, json={"data": {"is_free_tier": "synthetic-sensitive-value"}})

    client = real_client(transport=httpx.MockTransport(handler), follow_redirects=False)
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: client)
    assert main() == 1
    output = capsys.readouterr()
    assert output.out == ""
    assert "synthetic" not in output.err


def test_non_official_base_url_is_rejected_before_authentication(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://example.invalid/secret")
    assert main() == 1
    assert "example.invalid" not in capsys.readouterr().err
