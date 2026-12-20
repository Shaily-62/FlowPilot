"""Demo-mode accounts (no FastAPI dependency so it is unit-tested). Labelled demo only: no password, synthetic data.
Production uses Supabase Auth; this registry is disabled when DEMO_MODE=false."""
from __future__ import annotations
import re, secrets
from dataclasses import dataclass


@dataclass(frozen=True)
class DemoUser:
    user_id: str
    role: str
    name: str
    is_demo: bool = True


FIXED = {
    "demo-meena": DemoUser("demo-meena", "merchant", "Meena Tailors (demo)"),
    "demo-imran": DemoUser("demo-imran", "gig", "Imran (demo)"),
    "demo-partner": DemoUser("demo-partner", "partner", "Paytm partner (demo)"),
}
_dynamic: dict[str, DemoUser] = {}
MAX_DYNAMIC = 500


def register(role: str, name: str) -> tuple[str, DemoUser]:
    if role not in ("merchant", "gig"):
        raise ValueError("Choose merchant or gig worker.")
    clean = re.sub(r"[^\w .'-]", "", name or "").strip()[:60]
    if len(clean) < 2:
        raise ValueError("Enter your name (at least 2 characters).")
    if len(_dynamic) >= MAX_DYNAMIC:
        raise ValueError("Too many demo accounts. Try again later.")
    token = "demo-new-" + secrets.token_urlsafe(16)
    user = DemoUser(token, role, f"{clean} (demo)")
    _dynamic[token] = user
    return token, user


def lookup(token: str) -> DemoUser | None:
    return FIXED.get(token) or _dynamic.get(token)
