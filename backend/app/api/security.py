"""Authentication and authorisation. Every route depends on current_user(); role checks happen HERE, on the backend.
Production: verify the Supabase JWT (HS256, SUPABASE_JWT_SECRET) and read the role from app_metadata (set server-side only,
never user_metadata, which users can edit). Demo mode: labelled demo tokens, enabled only when DEMO_MODE=true."""
from __future__ import annotations
import os
from dataclasses import dataclass
from fastapi import Depends, Header, HTTPException


@dataclass(frozen=True)
class User:
    user_id: str
    role: str          # merchant | gig | partner
    name: str
    is_demo: bool = False


from . import demo_accounts

DEMO_USERS = {t: User(u.user_id, u.role, u.name, True) for t, u in demo_accounts.FIXED.items()}


def demo_mode() -> bool:
    return os.getenv("DEMO_MODE", "true").lower() == "true"


def current_user(authorization: str | None = Header(default=None)) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Sign in to continue.")
    token = authorization[7:].strip()
    if demo_mode():
        d = demo_accounts.lookup(token)
        if d:
            return User(d.user_id, d.role, d.name, True)
    secret = os.getenv("SUPABASE_JWT_SECRET")
    if not secret:
        raise HTTPException(401, "Invalid or unsupported token.")
    try:
        import jwt
        claims = jwt.decode(token, secret, algorithms=["HS256"], audience="authenticated")
    except Exception:
        raise HTTPException(401, "Invalid or expired token.")
    role = (claims.get("app_metadata") or {}).get("role")
    if role not in ("merchant", "gig", "partner"):
        raise HTTPException(403, "Your account has no role yet. Complete onboarding.")
    return User(claims["sub"], role, (claims.get("user_metadata") or {}).get("full_name", "User"))


def require(*roles: str):
    def dep(user: User = Depends(current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(403, "This area is not available for your account type.")
        return user
    return dep
