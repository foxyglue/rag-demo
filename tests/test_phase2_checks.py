from types import SimpleNamespace
from typing import Any, cast

import httpx2 as httpx
import pytest
from pydantic import SecretStr

from scripts.phase2_checks import (
    PROJECT,
    CheckError,
    SetupSettings,
    preflight,
    request_json,
    role_present,
)


@pytest.mark.parametrize(
    "value",
    [
        "http://test.cloud.qdrant.io",
        "https://test.cloud.qdrant.io.evil.invalid",
        "https://secret@test.cloud.qdrant.io",
        "https://test.cloud.qdrant.io/path",
        "https://test.cloud.qdrant.io?key=synthetic",
        "https://test.cloud.qdrant.io:1234",
    ],
)
def test_qdrant_origin_rejects_credential_exfiltration(value: str) -> None:
    with pytest.raises(ValueError):
        SetupSettings.safe_qdrant(value)


def test_qdrant_origin_accepts_cloud_https() -> None:
    assert SetupSettings.safe_qdrant("https://test.cloud.qdrant.io:6333/") == (
        "https://test.cloud.qdrant.io:6333"
    )


def test_conditional_grant_is_not_claimed_as_effective_access() -> None:
    binding: dict[str, Any] = {
        "role": "roles/datastore.user",
        "members": ["serviceAccount:synthetic"],
    }
    assert role_present({"bindings": [binding]}, binding["role"], binding["members"][0])
    binding["condition"] = {"expression": "false"}
    assert not role_present({"bindings": [binding]}, binding["role"], binding["members"][0])


def test_provider_errors_never_echo_body_key_or_url() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="synthetic-secret-provider-body")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(CheckError) as error:
            request_json(client, "GET", "https://synthetic-secret.cloud.qdrant.io/")
    assert str(error.value) == "External provider: HTTP 403; response body suppressed"


def test_only_explicit_missing_resource_may_return_none() -> None:
    with httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(404))) as client:
        assert request_json(client, "GET", "https://example.invalid", missing_ok=True) is None
        with pytest.raises(CheckError):
            request_json(client, "GET", "https://example.invalid")


def test_empty_key_is_rejected_before_network_access() -> None:
    with pytest.raises(ValueError):
        SetupSettings.nonempty_secret(SecretStr("   "))


@pytest.mark.parametrize("queue_missing", [False, True])
def test_preflight_uses_read_only_iam_posts_and_checks_exact_scopes(queue_missing: bool) -> None:
    api = f"serviceAccount:rag-api-dev@{PROJECT}.iam.gserviceaccount.com"
    worker = f"serviceAccount:rag-worker-dev@{PROJECT}.iam.gserviceaccount.com"
    settings = cast(
        SetupSettings,
        SimpleNamespace(
            gcs_bucket_name="synthetic-bucket",
            cloud_tasks_queue="rag-ingestion-dev",
            task_invoker_service_account=f"rag-tasks-invoker-dev@{PROJECT}.iam.gserviceaccount.com",
            vite_firebase_app_id="synthetic-app",
            vite_firebase_api_key=SecretStr("synthetic-key"),
            vite_firebase_auth_domain="synthetic.firebaseapp.com",
        ),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        host, path = request.url.host, request.url.path
        if path.endswith(":getIamPolicy"):
            assert request.method == "POST"
            if host == "cloudresourcemanager.googleapis.com":
                return httpx.Response(
                    200,
                    json={
                        "bindings": [
                            {"role": "roles/datastore.user", "members": [api, worker]},
                        ]
                    },
                )
            if host == "iam.googleapis.com":
                assert request.url.params["options.requestedPolicyVersion"] == "3"
                return httpx.Response(
                    200,
                    json={
                        "bindings": [
                            {"role": "roles/iam.serviceAccountUser", "members": [api]},
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "bindings": [
                        {"role": "roles/cloudtasks.enqueuer", "members": [api]},
                    ]
                },
            )
        assert request.method == "GET"
        if host == "storage.googleapis.com":
            if path.endswith("/iam"):
                return httpx.Response(
                    200,
                    json={
                        "bindings": [
                            {"role": "roles/storage.objectUser", "members": [api, worker]},
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "location": "US-CENTRAL1",
                    "storageClass": "STANDARD",
                    "iamConfiguration": {
                        "uniformBucketLevelAccess": {"enabled": True},
                        "publicAccessPrevention": "enforced",
                    },
                    "softDeletePolicy": {"retentionDurationSeconds": "604800"},
                },
            )
        if host == "firestore.googleapis.com":
            return httpx.Response(
                200, json={"locationId": "us-central1", "type": "FIRESTORE_NATIVE"}
            )
        if host == "cloudtasks.googleapis.com":
            if queue_missing:
                return httpx.Response(404)
            return httpx.Response(
                200,
                json={
                    "state": "PAUSED",
                    "rateLimits": {"maxConcurrentDispatches": 2, "maxDispatchesPerSecond": 1},
                    "retryConfig": {"maxAttempts": 4, "minBackoff": "5s", "maxBackoff": "60s"},
                },
            )
        if host == "iam.googleapis.com":
            return httpx.Response(200, json={"disabled": False})
        if host == "identitytoolkit.googleapis.com":
            return httpx.Response(200, json={"enabled": True, "authorizedDomains": ["localhost"]})
        if host == "firebase.googleapis.com":
            return httpx.Response(
                200,
                json={
                    "projectId": PROJECT,
                    "appId": "synthetic-app",
                    "apiKey": "synthetic-key",
                    "authDomain": "synthetic.firebaseapp.com",
                },
            )
        if path.endswith("/cloud.firestore"):
            return httpx.Response(
                200, json={"rulesetName": f"projects/{PROJECT}/rulesets/synthetic"}
            )
        return httpx.Response(
            200,
            json={
                "source": {
                    "files": [
                        {
                            "content": (
                                "rules_version = '2'; service cloud.firestore {"
                                " match /databases/{database}/documents {"
                                " match /{document=**} { allow read, write: if false; } } }"
                            )
                        }
                    ]
                }
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = preflight(settings, client)
    assert result["queue"]["exists_in_iowa"] is not queue_missing
    if not queue_missing:
        assert all(all(section.values()) for section in result.values())
