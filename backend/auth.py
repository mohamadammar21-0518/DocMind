import os
from functools import lru_cache
from hashlib import sha256
from hmac import compare_digest
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

bearer = HTTPBearer(auto_error=False)


@lru_cache(maxsize=4)
def clerk_keys(issuer: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{issuer}/.well-known/jwks.json", timeout=5)


def session_owner(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    issuer = os.getenv("CLERK_ISSUER", "").rstrip("/")
    origins = {origin.strip() for origin in os.getenv("CLERK_AUTHORIZED_PARTIES", "").split(",")} - {""}
    if not issuer.startswith("https://") or not origins:
        raise HTTPException(503, "Sign-in is unavailable.")
    if credentials is None:
        raise HTTPException(401, "Sign-in required.", headers={"WWW-Authenticate": "Bearer"})
    try:
        token = credentials.credentials
        key = clerk_keys(issuer).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token, key.key, algorithms=["RS256"], issuer=issuer,
            options={"require": ["exp", "nbf", "iat", "sub", "sid", "azp"]},
        )
        if claims["azp"] not in origins or claims.get("sts") == "pending":
            raise jwt.InvalidTokenError()
    except jwt.PyJWKClientConnectionError as exc:
        raise HTTPException(503, "Sign-in is temporarily unavailable.") from exc
    except (jwt.PyJWTError, TypeError) as exc:
        raise HTTPException(401, "Invalid session.", headers={"WWW-Authenticate": "Bearer"}) from exc
    return sha256(f"{issuer}:{claims['sub']}".encode()).hexdigest()


OwnedSession = Annotated[str, Depends(session_owner)]


def require_admin(x_admin_api_key: str = Header(default="")) -> None:
    key = os.getenv("ADMIN_API_KEY", "")
    if not key or not compare_digest(x_admin_api_key.encode(), key.encode()):
        raise HTTPException(403, "Forbidden")
