"""Account endpoints.

In ``AUTH_MODE=supabase`` the frontend talks to Supabase Auth directly (sign up, login, password
recovery emails) and only ``/me`` is used here. In ``AUTH_MODE=local`` this router implements the
same flows itself.
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.api import serializers as ser
from app.api.deps import current_user, ensure_profile
from app.core.config import get_settings
from app.core.logging import log
from app.core.ratelimit import client_ip, limiter
from app.core.security import hash_password, hash_token, issue_local_token, new_reset_token, verify_password
from app.db.models import LocalCredential, Profile
from app.db.session import get_db, is_postgres

router = APIRouter(prefix="/api", tags=["auth"])
logger = logging.getLogger("b2c.auth")


class SignupIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str | None = Field(default=None, max_length=80)

    @field_validator("password")
    @classmethod
    def strong(cls, v: str) -> str:
        if v.isdigit() or v.isalpha() or v.lower() in ("password", "password1", "12345678"):
            raise ValueError("Use at least 8 characters with a mix of letters and numbers or symbols.")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    password: str = Field(min_length=8, max_length=128)


class ProfilePatch(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)


def _local_only() -> None:
    if get_settings().auth_mode != "local":
        raise HTTPException(404, "Authentication is handled by Supabase in this deployment.")


def _session(cred: LocalCredential, profile: Profile) -> dict:
    token, exp = issue_local_token(cred.user_id, cred.email, cred.token_version)
    return {"access_token": token, "token_type": "bearer", "expires_at": exp, "user": ser.profile(profile)}


@router.post("/auth/signup", status_code=201)
def signup(body: SignupIn, request: Request, db: Session = Depends(get_db)) -> dict:
    _local_only()
    limiter.check(f"signup:{client_ip(request)}", 10, 3600)
    email = body.email.lower()
    if db.scalar(select(LocalCredential).where(LocalCredential.email == email)):
        raise HTTPException(409, "An account with this email already exists. Try signing in.")
    uid = uuid.uuid4()
    if is_postgres(db):  # mirror Supabase: auth.users row → trigger creates the profile
        db.execute(text("insert into auth.users (id, email, raw_user_meta_data) values (:id, :e, "
                        "cast(:m as jsonb)) on conflict do nothing"),
                   {"id": uid, "e": email, "m": json.dumps({"display_name": body.display_name or ""})})
    cred = LocalCredential(user_id=uid, email=email, password_hash=hash_password(body.password))
    db.add(cred)
    db.commit()
    profile = ensure_profile(db, uid, email, body.display_name)
    if body.display_name:
        profile.display_name = body.display_name
        db.commit()
    log(logger, logging.INFO, "user signed up", user_id=str(uid))
    return _session(cred, profile)


@router.post("/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)) -> dict:
    _local_only()
    limiter.check(f"login:{client_ip(request)}", 20, 300)
    cred = db.scalar(select(LocalCredential).where(LocalCredential.email == body.email.lower()))
    if cred is None or not verify_password(body.password, cred.password_hash):
        raise HTTPException(401, "Incorrect email or password.")
    profile = ensure_profile(db, cred.user_id, cred.email)
    if profile.is_disabled:
        raise HTTPException(403, "This account is disabled.")
    return _session(cred, profile)


@router.post("/auth/logout")
def logout(user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    if get_settings().auth_mode == "local":
        cred = db.get(LocalCredential, user.id)
        if cred:
            cred.token_version += 1  # revokes every outstanding token for this user
            db.commit()
    return {"ok": True}


@router.post("/auth/forgot-password")
def forgot_password(body: ForgotIn, request: Request, db: Session = Depends(get_db)) -> dict:
    _local_only()
    limiter.check(f"forgot:{client_ip(request)}", 5, 3600)
    s = get_settings()
    cred = db.scalar(select(LocalCredential).where(LocalCredential.email == body.email.lower()))
    out: dict = {"ok": True, "message": "If an account exists for that email, a reset link has been sent."}
    if cred:
        token, digest = new_reset_token()
        cred.reset_token_hash = digest
        cred.reset_expires_at = datetime.now(timezone.utc) + timedelta(hours=1)
        db.commit()
        link = f"{s.cors_origins[0] if s.cors_origins else ''}/reset-password?token={token}"
        # No email provider is wired into local mode. In development the link is returned so the flow can be
        # completed; in production use AUTH_MODE=supabase (which sends real emails).
        if s.app_env != "production":
            out["dev_reset_url"] = link
        log(logger, logging.INFO, "password reset requested", user_id=str(cred.user_id))
    return out


@router.post("/auth/reset-password")
def reset_password(body: ResetIn, db: Session = Depends(get_db)) -> dict:
    _local_only()
    cred = db.scalar(select(LocalCredential).where(LocalCredential.reset_token_hash == hash_token(body.token)))
    expires = cred.reset_expires_at if cred else None
    if expires is not None and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if cred is None or expires is None or expires < datetime.now(timezone.utc):
        raise HTTPException(400, "This reset link is invalid or has expired.")
    SignupIn.strong(body.password)
    cred.password_hash = hash_password(body.password)
    cred.reset_token_hash, cred.reset_expires_at = None, None
    cred.token_version += 1
    db.commit()
    return {"ok": True}


@router.get("/me")
def me(user: Profile = Depends(current_user)) -> dict:
    return ser.profile(user)


@router.patch("/me")
def update_me(body: ProfilePatch, user: Profile = Depends(current_user), db: Session = Depends(get_db)) -> dict:
    user.display_name = body.display_name.strip()
    db.commit()
    return ser.profile(user)
