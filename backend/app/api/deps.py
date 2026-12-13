from __future__ import annotations

import uuid
from typing import TypeVar

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.ratelimit import client_ip, limiter
from app.core.security import AuthError, verify_token
from app.db.models import Base, LocalCredential, Profile
from app.db.session import get_db
from app.services import ledger

T = TypeVar("T", bound=Base)


def ensure_profile(db: Session, user_id: uuid.UUID, email: str, display_name: str | None = None) -> Profile:
    s = get_settings()
    profile = db.get(Profile, user_id)
    if profile is None:
        profile = Profile(id=user_id, email=email.lower(), display_name=display_name or email.split("@")[0],
                          credits_balance=0)
        db.add(profile)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            profile = db.get(Profile, user_id)
            if profile is None:
                raise HTTPException(409, "An account with this email already exists.") from None
        ledger.grant(db, user_id, s.signup_credits, f"signup:{user_id}", "Welcome credits")
        db.commit()
        db.refresh(profile)
    elif profile.credits_balance == 0 and not db.scalar(
            select(ledger.CreditTransaction.id).where(ledger.CreditTransaction.idempotency_key == f"signup:{user_id}")):
        # profile created by the Supabase signup trigger: grant welcome credits once
        profile.credits_balance = 0
        ledger.grant(db, user_id, s.signup_credits, f"signup:{user_id}", "Welcome credits")
        db.commit()
        db.refresh(profile)
    if profile.email.lower() in s.admin_email_set and profile.role != "admin":
        profile.role = "admin"
        db.commit()
    return profile


def current_user(request: Request, db: Session = Depends(get_db)) -> Profile:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in.", headers={"WWW-Authenticate": "Bearer"})
    try:
        ident = verify_token(auth[7:].strip())
    except AuthError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has expired. Please sign in again.") from e
    if get_settings().auth_mode == "local":
        cred = db.get(LocalCredential, ident.user_id)
        if cred is None or cred.token_version != ident.token_version:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has ended. Please sign in again.")
    profile = ensure_profile(db, ident.user_id, ident.email)
    if profile.is_disabled:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account is disabled.")
    limiter.check(f"user:{profile.id}", get_settings().rate_limit_per_minute * 3, 60)
    request.state.user_id = str(profile.id)
    return profile


def admin_user(user: Profile = Depends(current_user)) -> Profile:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Administrator access required.")
    return user


def owned(db: Session, model: type[T], obj_id: uuid.UUID, user: Profile) -> T:
    """Fetch a row and enforce ownership. Returns 404 (not 403) to avoid leaking existence."""
    obj = db.get(model, obj_id)
    if obj is None or getattr(obj, "user_id", None) != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__name__} not found.")
    return obj


def rate_limit(key: str, limit: int, window: int):  # noqa: ANN201
    def dep(request: Request) -> None:
        uid = getattr(request.state, "user_id", None)
        limiter.check(f"{key}:{uid or client_ip(request)}", limit, window)
    return dep
