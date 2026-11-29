"""Bounded, host-only Phase 2 checks. Never imported by the application."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx2 as httpx
from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from shared.config import load_settings

PROJECT = "rag-demo-516105"
GEMINI_PROJECT = "gen-lang-client-0365403852"
REGION = "us-central1"


class CheckError(Exception):
    """Only constant, non-sensitive messages may be passed to this exception."""


class SetupSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    gcp_project_id: Literal["rag-demo-516105"]
    gcp_region: Literal["us-central1"]
    gcs_bucket_name: str
    firestore_database: Literal["(default)"] = "(default)"
    firebase_project_id: Literal["rag-demo-516105"]
    cloud_tasks_queue: Literal["rag-ingestion-dev"]
    task_invoker_service_account: Literal[
        "rag-tasks-invoker-dev@rag-demo-516105.iam.gserviceaccount.com"
    ]
    gemini_api_key: SecretStr
    openrouter_api_key: SecretStr
    openrouter_base_url: Literal["https://openrouter.ai/api/v1"]
    qdrant_url: str
    qdrant_api_key: SecretStr
    vite_firebase_api_key: SecretStr
    vite_firebase_auth_domain: str
    vite_firebase_project_id: Literal["rag-demo-516105"]
    vite_firebase_app_id: str

    @field_validator(
        "gemini_api_key", "openrouter_api_key", "qdrant_api_key", "vite_firebase_api_key"
    )
    @classmethod
    def nonempty_secret(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("Required local key is missing")
        return SecretStr(value.get_secret_value().strip())

    @field_validator("gcs_bucket_name")
    @classmethod
    def safe_bucket(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]", value):
            raise ValueError("Invalid bucket name")
        return value

    @field_validator("qdrant_url")
    @classmethod
    def safe_qdrant(cls, value: str) -> str:
        parsed = urlsplit(value)
        if (
            parsed.scheme != "https"
            or not (parsed.hostname or "").endswith(".cloud.qdrant.io")
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443, 6333)
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("Invalid Qdrant origin")
        return value.rstrip("/")


def cloud_cli(*args: str) -> Any:
    executable = (
        Path(os.environ["LOCALAPPDATA"]) / "Google/Cloud SDK/google-cloud-sdk/bin/gcloud.cmd"
    )
    result = subprocess.run(
        [str(executable), *args], capture_output=True, text=True, timeout=45, check=False
    )
    if result.returncode:
        raise CheckError("Cloud CLI read failed; details suppressed")
    return json.loads(result.stdout)


def adc_token() -> SecretStr:
    executable = (
        Path(os.environ["LOCALAPPDATA"]) / "Google/Cloud SDK/google-cloud-sdk/bin/gcloud.cmd"
    )
    result = subprocess.run(
        [str(executable), "auth", "application-default", "print-access-token"],
        capture_output=True,
        text=True,
        timeout=45,
        check=False,
    )
    if result.returncode or not result.stdout.strip():
        raise CheckError("ADC refresh failed; credential output suppressed")
    return SecretStr(result.stdout.strip())


def request_json(
    client: httpx.Client, method: str, url: str, *, missing_ok: bool = False, **kwargs: Any
) -> Any:
    response = client.request(method, url, **kwargs)
    if missing_ok and response.status_code == 404:
        return None
    if not 200 <= response.status_code < 300:
        reason = ""
        try:
            for detail in response.json().get("error", {}).get("details", []):
                if detail.get("reason") in {
                    "SERVICE_DISABLED",
                    "IAM_PERMISSION_DENIED",
                    "ACCESS_TOKEN_SCOPE_INSUFFICIENT",
                    "USER_PROJECT_DENIED",
                    "CONSUMER_INVALID",
                }:
                    reason = f" ({detail['reason']})"
        except (ValueError, AttributeError):
            pass
        service = {
            "storage.googleapis.com": "GCS",
            "firestore.googleapis.com": "Firestore",
            "cloudtasks.googleapis.com": "Cloud Tasks",
            "cloudresourcemanager.googleapis.com": "Project IAM",
            "iam.googleapis.com": "Service account IAM",
            "identitytoolkit.googleapis.com": "Firebase Auth",
            "firebase.googleapis.com": "Firebase Web",
            "firebaserules.googleapis.com": "Firestore rules",
        }.get(urlsplit(url).hostname or "", "External provider")
        raise CheckError(
            f"{service}: HTTP {response.status_code}{reason}; response body suppressed"
        )
    return response.json() if response.content else {}


def role_present(policy: dict[str, Any], role: str, member: str) -> bool:
    return any(
        binding.get("role") == role
        and member in binding.get("members", [])
        and not binding.get("condition")
        for binding in policy.get("bindings", [])
    )


def preflight(settings: SetupSettings, client: httpx.Client) -> dict[str, Any]:
    """Read configuration; return booleans/counts, never raw provider objects."""
    output: dict[str, Any] = {}
    bucket = request_json(
        client, "GET", f"https://storage.googleapis.com/storage/v1/b/{settings.gcs_bucket_name}"
    )
    output["bucket"] = {
        "iowa": bucket.get("location", "").lower() == REGION,
        "standard": bucket.get("storageClass") == "STANDARD",
        "uniform_access": bucket.get("iamConfiguration", {})
        .get("uniformBucketLevelAccess", {})
        .get("enabled")
        is True,
        "public_access_prevention": bucket.get("iamConfiguration", {}).get("publicAccessPrevention")
        == "enforced",
        "soft_delete_7_days": bucket.get("softDeletePolicy", {}).get("retentionDurationSeconds")
        == "604800",
        "versioning_off": not bucket.get("versioning", {}).get("enabled", False),
        "autoclass_off": not bucket.get("autoclass", {}).get("enabled", False),
        "retention_lock_absent": not bucket.get("retentionPolicy", {}).get("isLocked", False),
    }
    database = request_json(
        client, "GET", f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)"
    )
    output["firestore"] = {
        "iowa": database.get("locationId") == REGION,
        "native": database.get("type") == "FIRESTORE_NATIVE",
        "standard": database.get("databaseEdition", "STANDARD") == "STANDARD",
        "pitr_off": database.get("pointInTimeRecoveryEnablement")
        != "POINT_IN_TIME_RECOVERY_ENABLED",
    }
    queue_path = f"projects/{PROJECT}/locations/{REGION}/queues/{settings.cloud_tasks_queue}"
    queue = (
        request_json(
            client, "GET", f"https://cloudtasks.googleapis.com/v2/{queue_path}", missing_ok=True
        )
        or {}
    )
    output["queue"] = {
        "exists_in_iowa": bool(queue),
        "paused": queue.get("state") == "PAUSED",
        "concurrency_2": queue.get("rateLimits", {}).get("maxConcurrentDispatches") == 2,
        "dispatch_rate_1": queue.get("rateLimits", {}).get("maxDispatchesPerSecond") == 1,
        "max_attempts_4": queue.get("retryConfig", {}).get("maxAttempts") == 4,
        "min_backoff_5s": queue.get("retryConfig", {}).get("minBackoff") == "5s",
        "max_backoff_60s": queue.get("retryConfig", {}).get("maxBackoff") == "60s",
    }
    bucket_policy = request_json(
        client, "GET", f"https://storage.googleapis.com/storage/v1/b/{settings.gcs_bucket_name}/iam"
    )
    project_policy = request_json(
        client,
        "POST",
        f"https://cloudresourcemanager.googleapis.com/v1/projects/{PROJECT}:getIamPolicy",
        json={"options": {"requestedPolicyVersion": 3}},
    )
    queue_policy = (
        request_json(
            client,
            "POST",
            f"https://cloudtasks.googleapis.com/v2/{queue_path}:getIamPolicy",
            json={"options": {"requestedPolicyVersion": 3}},
        )
        if queue
        else {}
    )
    invoker_policy = request_json(
        client,
        "POST",
        "https://iam.googleapis.com/v1/projects/"
        f"{PROJECT}/serviceAccounts/{settings.task_invoker_service_account}:getIamPolicy",
        params={"options.requestedPolicyVersion": 3},
    )
    output["iam"] = {}
    for account in ("rag-api-dev", "rag-worker-dev", "rag-tasks-invoker-dev"):
        email = f"{account}@{PROJECT}.iam.gserviceaccount.com"
        info = request_json(
            client,
            "GET",
            f"https://iam.googleapis.com/v1/projects/{PROJECT}/serviceAccounts/{email}",
        )
        member = f"serviceAccount:{email}"
        output["iam"][f"{account}_enabled"] = not info.get("disabled", False)
        output["iam"][f"{account}_no_owner_editor"] = not any(
            role_present(project_policy, role, member) for role in ("roles/owner", "roles/editor")
        )
        if account != "rag-tasks-invoker-dev":
            output["iam"][f"{account}_bucket_access"] = role_present(
                bucket_policy, "roles/storage.objectUser", member
            )
            output["iam"][f"{account}_firestore_access"] = role_present(
                project_policy, "roles/datastore.user", member
            )
    api_member = f"serviceAccount:rag-api-dev@{PROJECT}.iam.gserviceaccount.com"
    output["iam"]["api_queue_enqueuer"] = role_present(
        queue_policy, "roles/cloudtasks.enqueuer", api_member
    )
    output["iam"]["api_act_as_invoker"] = role_present(
        invoker_policy, "roles/iam.serviceAccountUser", api_member
    )
    output["iam"]["no_project_wide_storage_tasks_actas"] = not any(
        role_present(project_policy, role, member)
        for role, member in (
            ("roles/storage.objectUser", api_member),
            (
                "roles/storage.objectUser",
                f"serviceAccount:rag-worker-dev@{PROJECT}.iam.gserviceaccount.com",
            ),
            ("roles/cloudtasks.enqueuer", api_member),
            ("roles/iam.serviceAccountUser", api_member),
        )
    )
    auth_config = request_json(
        client, "GET", f"https://identitytoolkit.googleapis.com/admin/v2/projects/{PROJECT}/config"
    )
    google_signin = request_json(
        client,
        "GET",
        "https://identitytoolkit.googleapis.com/admin/v2/"
        f"projects/{PROJECT}/defaultSupportedIdpConfigs/google.com",
    )
    web_config = request_json(
        client,
        "GET",
        f"https://firebase.googleapis.com/v1beta1/projects/{PROJECT}/webApps/"
        f"{settings.vite_firebase_app_id}/config",
    )
    output["firebase"] = {
        "google_signin_enabled": google_signin.get("enabled") is True,
        "localhost_authorized": "localhost" in auth_config.get("authorizedDomains", []),
        "web_project_matches": web_config.get("projectId") == PROJECT,
        "web_app_matches": web_config.get("appId") == settings.vite_firebase_app_id,
        "web_key_matches": web_config.get("apiKey")
        == settings.vite_firebase_api_key.get_secret_value(),
        "auth_domain_matches": web_config.get("authDomain") == settings.vite_firebase_auth_domain,
    }
    release = request_json(
        client,
        "GET",
        f"https://firebaserules.googleapis.com/v1/projects/{PROJECT}/releases/cloud.firestore",
    )
    ruleset = release.get("rulesetName", "")
    if not re.fullmatch(rf"projects/{PROJECT}/rulesets/[A-Za-z0-9-]+", ruleset):
        raise CheckError("Unexpected Firestore ruleset reference")
    rules = request_json(client, "GET", f"https://firebaserules.googleapis.com/v1/{ruleset}")
    source = "".join(file.get("content", "") for file in rules.get("source", {}).get("files", []))
    source = re.sub(r"//[^\n]*|/\*.*?\*/", "", source, flags=re.DOTALL)
    compact = re.sub(r"\s+", "", source)
    expected = (
        "rules_version='2';servicecloud.firestore{match/databases/{database}/documents{"
        "match/{document=**}{allowread,write:iffalse;}}}"
    )
    output["firestore"]["exact_deny_all_client_rules"] = compact == expected
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        settings = SetupSettings()  # type: ignore[call-arg]
        runtime = load_settings()
        if runtime.allow_paid_models or runtime.llm_fallback_enabled:
            raise CheckError("Runtime guards must remain enabled")
        token = adc_token()
        with httpx.Client(
            headers={
                "Authorization": f"Bearer {token.get_secret_value()}",
                "x-goog-user-project": PROJECT,
            },
            timeout=20,
            follow_redirects=False,
            trust_env=False,
        ) as client:
            result = preflight(settings, client)
        print(json.dumps(result, indent=2))
        return 0 if all(all(section.values()) for section in result.values()) else 1
    except CheckError as error:
        print(str(error), file=sys.stderr)
    except Exception:
        print("Phase 2 check failed; configuration/credential details suppressed.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
