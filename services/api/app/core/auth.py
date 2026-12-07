# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Supabase JWT verification (§9.2). Asymmetric signing keys are checked against the project's JWKS
(cached by PyJWKClient); projects on the legacy shared secret use HS256 with SUPABASE_JWT_SECRET."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Depends, Request

from ..config import Settings, get_settings
from .errors import ApiError


@dataclass(frozen=True)
class User:
    id: str
    role: str = "authenticated"


@lru_cache
def _jwks_client(url: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def verify_token(token: str, s: Settings) -> User:
    try:
        alg = jwt.get_unverified_header(token).get("alg", "")
        if alg == "HS256":
            if not s.supabase_jwt_secret:
                raise ApiError(401, "unauthorized", "HS256 tokens are not accepted by this server.")
            key = s.supabase_jwt_secret
        else:
            if not s.jwks_url:
                raise ApiError(500, "misconfigured", "No JWKS URL configured.")
            key = _jwks_client(s.jwks_url).get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=[alg] if alg in ("HS256", "RS256", "ES256") else [],
                            audience=s.jwt_audience, options={"require": ["sub", "exp"]})
    except ApiError:
        raise
    except jwt.PyJWTError as e:
        raise ApiError(401, "unauthorized", f"Invalid token: {e}") from e
    return User(id=claims["sub"], role=claims.get("role", "authenticated"))


def current_user(request: Request, s: Settings = Depends(get_settings)) -> User:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise ApiError(401, "unauthorized", "Missing bearer token.")
    user = verify_token(header[7:].strip(), s)
    request.state.user_id = user.id
    return user
