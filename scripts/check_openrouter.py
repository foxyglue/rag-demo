"""Read OpenRouter key metadata without making inference requests."""

import json
import sys
from typing import Literal

import httpx2 as httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

KEY_URL = "https://openrouter.ai/api/v1/key"


class SetupSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    openrouter_api_key: SecretStr = SecretStr("")
    openrouter_base_url: Literal["https://openrouter.ai/api/v1"] = "https://openrouter.ai/api/v1"


class FreeDailyRequests(BaseModel):
    used: int = Field(ge=0)
    limit: int = Field(ge=0)
    remaining: int


class KeyData(BaseModel):
    is_free_tier: bool
    limit: float | None = None
    limit_remaining: float | None = None
    usage: float | None = None
    usage_daily: float | None = None
    free_model_daily_requests: FreeDailyRequests | None = None


class KeyResponse(BaseModel):
    data: KeyData


def check_key(client: httpx.Client, key: SecretStr) -> KeyData:
    if not key.get_secret_value().strip():
        raise ValueError("Set OPENROUTER_API_KEY in the local .env file first.")
    response = client.get(KEY_URL, headers={"Authorization": f"Bearer {key.get_secret_value()}"})
    response.raise_for_status()
    return KeyResponse.model_validate(response.json()).data


def main() -> int:
    try:
        settings = SetupSettings()
        with httpx.Client(timeout=15, follow_redirects=False, trust_env=False) as client:
            data = check_key(client, settings.openrouter_api_key)
    except httpx.HTTPStatusError as error:
        print(
            f"OpenRouter metadata check failed: HTTP {error.response.status_code}.", file=sys.stderr
        )
        return 1
    except httpx.RequestError:
        print("OpenRouter metadata connection failed; no automatic retry.", file=sys.stderr)
        return 1
    except (ValidationError, json.JSONDecodeError):
        print("Invalid setup configuration or unexpected metadata response.", file=sys.stderr)
        return 1
    except ValueError:
        print("Check OPENROUTER_API_KEY in the local .env file.", file=sys.stderr)
        return 1
    print(json.dumps(data.model_dump(mode="json"), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
