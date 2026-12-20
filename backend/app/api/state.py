"""In-memory application state (demo/prototype persistence). supabase/migrations/*.sql is the production schema;
a SQL repository implementing the same access pattern is the next step. Nothing here is shared between users:
every accessor takes the verified user id."""
from __future__ import annotations
import threading
from dataclasses import dataclass, field
from datetime import date
from ..core import synth
from ..core.classifier import TransactionClassifier
from ..core.wallet import WalletService


@dataclass
class UserData:
    role: str
    name: str
    sales: list = field(default_factory=list)
    settlements: list = field(default_factory=list)
    expenses: list = field(default_factory=list)
    earnings: list = field(default_factory=list)
    payouts: list = field(default_factory=list)
    payables: list = field(default_factory=list)
    profile: dict = field(default_factory=dict)
    buffer: float = 0.0
    keys: set = field(default_factory=set)
    previews: dict = field(default_factory=dict)
    imports: list = field(default_factory=list)
    file_hashes: set = field(default_factory=set)
    recommendations: list = field(default_factory=list)
    anomaly_review: dict = field(default_factory=dict)
    onboarded: bool = False
    sample_loaded: bool = False


class AppState:
    def __init__(self):
        self.lock = threading.RLock()
        self.users: dict[str, UserData] = {}
        self.wallet = WalletService()
        self.classifiers: dict[str, TransactionClassifier] = {}
        self.conversations: list[dict] = []
        self.proposal_meta: dict[str, dict] = {}
        self.seed_demo()

    def seed_demo(self):
        m, g = synth.meena(), synth.imran()
        self.users["demo-meena"] = UserData("merchant", m["name"], sales=m["sales"], settlements=m["settlements"], expenses=m["expenses"], payables=m["payables"],
                                            buffer=m["buffer"], onboarded=True, profile=dict(business_name=m["name"], category="tailoring", demo=True))
        self.users["demo-imran"] = UserData("gig", g["name"], earnings=g["earnings"], expenses=g["personal_expenses"], profile=g["profile"], onboarded=True)
        self.users["demo-partner"] = UserData("partner", "Paytm partner (demo)", onboarded=True)
        self.wallet.seed_balance("demo-meena", "main", m["wallet_main"])
        self.wallet.seed_balance("demo-imran", "main", g["wallet_main"])
        self.wallet.seed_balance("demo-imran", "savings", g["profile"]["goal"]["saved"], "Demo goal savings so far")

    def get(self, user) -> UserData:
        with self.lock:
            if user.user_id not in self.users:
                self.users[user.user_id] = UserData(user.role, user.name)
            return self.users[user.user_id]

    def classifier(self, user_id: str) -> TransactionClassifier:
        return self.classifiers.setdefault(user_id, TransactionClassifier())


def today() -> date:
    import os
    return synth.TODAY if os.getenv("DEMO_MODE", "true").lower() == "true" and not os.getenv("USE_REAL_DATE") else date.today()
