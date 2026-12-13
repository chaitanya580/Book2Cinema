"""Authentication.

Two interchangeable modes, both yielding a verified (user_id, email) identity:

* ``supabase``: the frontend signs in with Supabase Auth; the backend verifies the access token
  (asymmetric keys via the project's JWKS endpoint, or the legacy HS256 JWT secret).
* ``local``: self-contained email/password adapter (bcrypt + HS256 JWT signed with APP_SECRET), for
  local development, CI and demos before a Supabase project exists.

Roles are never taken from the token: they are read from ``profiles.role``.
"""
from __future__ import annotations

import hashlib
import secrets
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from app.core.config import get_settings

LOCAL_ISSUER = "book2cinema-local"
LOCAL_AUDIENCE = "authenticated"


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class Identity:
    user_id: uuid.UUID
    email: str
    token_version: int | None = None


# --------------------------------------------------------------------------- passwords
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode()[:72], bcrypt.gensalt(rounds=12)).decode()


def verify_password(password: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode()[:72], hashed.encode())
    except ValueError:
        return False


def new_reset_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hashlib.sha256(token.encode()).hexdigest()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --------------------------------------------------------------------------- local JWT
def issue_local_token(user_id: uuid.UUID, email: str, token_version: int) -> tuple[str, int]:
    s = get_settings()
    exp = datetime.now(timezone.utc) + timedelta(minutes=s.local_jwt_ttl_minutes)
    claims = {"sub": str(user_id), "email": email, "aud": LOCAL_AUDIENCE, "iss": LOCAL_ISSUER,
              "exp": exp, "iat": datetime.now(timezone.utc), "tv": token_version}
    return jwt.encode(claims, s.app_secret, algorithm="HS256"), int(exp.timestamp())


def _verify_local(token: str) -> Identity:
    s = get_settings()
    try:
        claims = jwt.decode(token, s.app_secret, algorithms=["HS256"], audience=LOCAL_AUDIENCE, issuer=LOCAL_ISSUER)
    except jwt.PyJWTError as e:
        raise AuthError(f"invalid token: {e.__class__.__name__}") from e
    return Identity(uuid.UUID(claims["sub"]), claims.get("email", ""), claims.get("tv"))


# --------------------------------------------------------------------------- supabase JWT
_jwks_client: jwt.PyJWKClient | None = None
_jwks_client_created = 0.0


def _jwks() -> jwt.PyJWKClient:
    global _jwks_client, _jwks_client_created
    s = get_settings()
    if _jwks_client is None or time.time() - _jwks_client_created > 3600:
        _jwks_client = jwt.PyJWKClient(f"{s.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json",
                                       cache_keys=True, lifespan=3600, timeout=10)
        _jwks_client_created = time.time()
    return _jwks_client


def _verify_supabase(token: str) -> Identity:
    s = get_settings()
    try:
        header = jwt.get_unverified_header(token)
        alg = header.get("alg", "")
        if alg == "HS256":
            if not s.supabase_jwt_secret:
                raise AuthError("HS256 Supabase token but SUPABASE_JWT_SECRET is not configured")
            claims = jwt.decode(token, s.supabase_jwt_secret, algorithms=["HS256"], audience="authenticated")
        elif alg in ("RS256", "ES256"):
            key = _jwks().get_signing_key_from_jwt(token)
            claims = jwt.decode(token, key.key, algorithms=[alg], audience="authenticated",
                                issuer=f"{s.supabase_url.rstrip('/')}/auth/v1")
        else:
            raise AuthError("unsupported token algorithm")
    except jwt.PyJWTError as e:
        raise AuthError(f"invalid token: {e.__class__.__name__}") from e
    if claims.get("role") not in (None, "authenticated"):
        raise AuthError("token is not a user session")
    return Identity(uuid.UUID(claims["sub"]), claims.get("email", ""))


def verify_token(token: str) -> Identity:
    if get_settings().auth_mode == "supabase":
        return _verify_supabase(token)
    return _verify_local(token)
