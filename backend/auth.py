import time
from typing import Any

from google.auth import jwt
from google.auth.transport.requests import Request
from google.oauth2.id_token import verify_firebase_token

from shared.lifecycle import Problem


def verify_token(token: str, project: str) -> str:
    if not project:
        raise Problem("AUTH_NOT_CONFIGURED", 503)
    if not token or len(token) > 8192:
        raise Problem("INVALID_TOKEN", 401)

    class BoundedRequest(Request):
        def __call__(self, *args: Any, **kwargs: Any) -> Any:
            kwargs["timeout"] = 10
            return super().__call__(*args, **kwargs)  # type: ignore[no-untyped-call]

    try:
        header = jwt.decode_header(token)  # type: ignore[no-untyped-call]
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise ValueError
        claims = verify_firebase_token(token, BoundedRequest(), audience=project)  # type: ignore[no-untyped-call]
        uid = claims.get("sub")
        if (
            claims.get("iss") != "https://securetoken.google.com/" + project
            or not isinstance(uid, str)
            or not 1 <= len(uid) <= 128
            or any(type(claims.get(field)) is not int for field in ("iat", "exp", "auth_time"))
            or claims["auth_time"] > time.time()
        ):
            raise ValueError
        return uid
    except Exception:
        raise Problem("INVALID_TOKEN", 401) from None
