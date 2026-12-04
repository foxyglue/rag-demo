import datetime
import time
from typing import Any

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from google.auth import crypt, jwt
from google.oauth2 import id_token

from backend.auth import verify_token
from shared.lifecycle import Problem


@pytest.fixture
def signer(monkeypatch: pytest.MonkeyPatch) -> Any:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "synthetic-test")])
    now = datetime.datetime.now(datetime.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    pem = cert.public_bytes(serialization.Encoding.PEM).decode()
    monkeypatch.setattr(id_token, "_fetch_certs", lambda *a, **k: {"test-key": pem})
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    return crypt.RSASigner.from_string(private, key_id="test-key")  # type: ignore[no-untyped-call]


def token(signer: Any, **changes: Any) -> str:
    now = int(time.time())
    claims = dict(
        iss="https://securetoken.google.com/test-project",
        aud="test-project",
        sub="verified-user",
        iat=now,
        exp=now + 3600,
        auth_time=now,
    )
    claims.update(changes)
    return str(jwt.encode(signer, claims).decode())  # type: ignore[no-untyped-call]


def test_signed_firebase_token(signer: Any) -> None:
    assert verify_token(token(signer), "test-project") == "verified-user"


@pytest.mark.parametrize(
    "changes",
    [
        {"aud": "wrong-project"},
        {"iss": "https://attacker.invalid"},
        {"exp": 1},
        {"iat": 9999999999},
        {"sub": ""},
        {"sub": "x" * 129},
        {"auth_time": 9999999999},
    ],
)
def test_invalid_claims(signer: Any, changes: dict[str, Any]) -> None:
    with pytest.raises(Problem, match="INVALID_TOKEN"):
        verify_token(token(signer, **changes), "test-project")


def test_forged_signature(signer: Any) -> None:
    signed = token(signer).split(".")
    signed[2] = "AAAA"
    with pytest.raises(Problem, match="INVALID_TOKEN"):
        verify_token(".".join(signed), "test-project")
