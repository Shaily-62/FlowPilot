"""SIMULATED wallet ledger. No real money moves and no Paytm API is called.
Flow: propose() -> review screen data -> confirm(explicit, idempotency key) -> adapter.execute() -> ledger entries + audit trail.
A future approved Paytm integration implements PaymentAdapter; nothing else in the app changes."""
from __future__ import annotations
import threading, uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable, Protocol
from .money import fmt_inr, parse_amount, q2

POCKETS = ("main", "spending", "bills", "savings")
KINDS = {"savings_allocation": ("main", "savings"), "merchant_payout": ("main", None)}
MAX_SINGLE_DEMO = Decimal("100000.00")
PROPOSAL_TTL = timedelta(minutes=15)
LABEL = "SIMULATED – no real money moved"


class WalletError(ValueError):
    pass


class ConflictError(WalletError):
    """Idempotency key re-used for a different proposal."""


class NotConfigured(RuntimeError):
    pass


@dataclass
class AdapterResult:
    ok: bool
    reference: str | None = None
    reason: str | None = None


class PaymentAdapter(Protocol):
    name: str
    simulated: bool
    def execute(self, action: dict) -> AdapterResult: ...


class SimulatedAdapter:
    name, simulated = "simulated_ledger", True

    def __init__(self):
        self.fail_next = False

    def execute(self, action: dict) -> AdapterResult:
        if self.fail_next:
            self.fail_next = False
            return AdapterResult(False, reason="Simulated failure (demo of the failed state)")
        return AdapterResult(True, reference="SIM-" + action["action_id"][:8].upper())


class PaytmLiveAdapter:
    """Integration boundary for a future, approved Paytm flow. Intentionally not implemented.
    Needed before this can be built: Paytm partner agreement, merchant/user consent flow, API credentials and
    sandbox, webhook signing secret, and compliance sign-off. Do not collect UPI PINs or imitate Paytm's authentication screens."""
    name, simulated = "paytm_live", False

    def execute(self, action: dict) -> AdapterResult:
        raise NotConfigured("Live Paytm APIs are not available in this prototype. Payments must go through an approved external journey.")


@dataclass
class WalletStore:
    """In-memory store for tests and demo mode. The SQL-backed store implements the same methods."""
    lock: threading.RLock = field(default_factory=threading.RLock)
    entries: list[dict] = field(default_factory=list)
    proposals: dict[str, dict] = field(default_factory=dict)
    actions: dict[str, dict] = field(default_factory=dict)
    keys: dict[tuple[str, str], str] = field(default_factory=dict)
    audit: list[dict] = field(default_factory=list)

    def balance(self, user_id: str, pocket: str) -> Decimal:
        return q2(sum((e["amount"] if e["direction"] == "credit" else -e["amount"] for e in self.entries
                       if e["user_id"] == user_id and e["pocket"] == pocket), Decimal(0)))

    def balances(self, user_id: str) -> dict:
        b = {p: self.balance(user_id, p) for p in POCKETS}
        b["total"] = q2(sum(b.values(), Decimal(0)))
        return b


class WalletService:
    def __init__(self, store: WalletStore | None = None, adapter: PaymentAdapter | None = None, now: Callable[[], datetime] | None = None):
        self.store = store or WalletStore()
        self.adapter = adapter or SimulatedAdapter()
        self.now = now or (lambda: datetime.now(timezone.utc))

    # -- helpers
    def _log(self, user_id: str, event: str, **detail):
        self.store.audit.append(dict(audit_id=str(uuid.uuid4()), user_id=user_id, event=event, detail=detail, ts=self.now().isoformat(), simulated=self.adapter.simulated))

    def seed_balance(self, user_id: str, pocket: str, amount, note: str = "Demo opening balance"):
        self._post(user_id, pocket, "credit", q2(amount), None, note)

    def _post(self, user_id, pocket, direction, amount, action_id, note):
        self.store.entries.append(dict(entry_id=str(uuid.uuid4()), user_id=user_id, pocket=pocket, direction=direction, amount=q2(amount),
                                       action_id=action_id, note=note, ts=self.now().isoformat(), simulated=True))

    # -- step 1: propose (review screen)
    def propose(self, user_id: str, kind: str, amount, purpose: str, destination: str | None = None, fee=0) -> dict:
        if kind not in KINDS:
            raise WalletError(f"Unknown action '{kind}'.")
        try:
            amt, fee_d = parse_amount(amount), parse_amount(fee)
        except ValueError as e:
            raise WalletError(str(e)) from e
        if amt <= 0:
            raise WalletError("Amount must be greater than zero.")
        if fee_d < 0:
            raise WalletError("Fee cannot be negative.")
        if amt > MAX_SINGLE_DEMO:
            raise WalletError(f"Demo limit is {fmt_inr(MAX_SINGLE_DEMO)} per action.")
        src, dst = KINDS[kind]
        if dst is None:
            if not destination or not destination.strip():
                raise WalletError("Choose who this payment is for.")
            dst_label = f"External payee: {destination.strip()[:80]} (not a real transfer)"
        else:
            dst_label = f"{dst} pocket"
        total = q2(amt + fee_d)
        bal = self.store.balance(user_id, src)
        pid = str(uuid.uuid4())
        p = dict(proposal_id=pid, user_id=user_id, kind=kind, amount=amt, fee=fee_d, total_debit=total, source=f"{src} pocket", source_pocket=src,
                 destination=dst_label, destination_pocket=dst, purpose=purpose.strip()[:200], status="proposed", created_at=self.now().isoformat(),
                 expires_at=(self.now() + PROPOSAL_TTL).isoformat(), source_balance=bal, sufficient_funds=bal >= total,
                 simulated=True, label=LABEL, requires_confirmation=True,
                 notice="Nothing happens until you confirm. This is a demo ledger, not a Paytm payment.")
        self.store.proposals[pid] = p
        self._log(user_id, "proposal_created", proposal_id=pid, kind=kind, amount=str(amt))
        return p

    # -- step 2: confirm
    def confirm(self, user_id: str, proposal_id: str, idempotency_key: str, confirmed: bool) -> dict:
        if confirmed is not True:
            raise WalletError("Explicit confirmation is required.")
        if not idempotency_key or len(idempotency_key) < 8:
            raise WalletError("An idempotency key of at least 8 characters is required.")
        with self.store.lock:
            prior = self.store.keys.get((user_id, idempotency_key))
            if prior:
                act = self.store.actions[prior]
                if act["proposal_id"] != proposal_id:
                    raise ConflictError("This idempotency key was already used for a different action.")
                return dict(act, replayed=True)
            p = self.store.proposals.get(proposal_id)
            if not p or p["user_id"] != user_id:
                raise WalletError("Proposal not found.")
            if p["status"] != "proposed":
                raise WalletError("This proposal has already been used.")
            if self.now() > datetime.fromisoformat(p["expires_at"]):
                p["status"] = "expired"
                raise WalletError("This proposal expired. Review the details and start again.")
            if self.store.balance(user_id, p["source_pocket"]) < p["total_debit"]:
                raise WalletError("Insufficient balance in the source pocket.")
            aid = str(uuid.uuid4())
            act = dict(action_id=aid, proposal_id=proposal_id, user_id=user_id, kind=p["kind"], amount=p["amount"], fee=p["fee"], source=p["source"],
                       destination=p["destination"], purpose=p["purpose"], status="pending", idempotency_key=idempotency_key,
                       simulated=self.adapter.simulated, label=LABEL if self.adapter.simulated else "LIVE", created_at=self.now().isoformat(),
                       failure_reason=None, reference=None, replayed=False)
            self.store.actions[aid] = act
            self.store.keys[(user_id, idempotency_key)] = aid
            p["status"] = "confirmed"
            self._log(user_id, "action_pending", action_id=aid)
            try:
                res = self.adapter.execute(act)
            except NotConfigured as e:
                res = AdapterResult(False, reason=str(e))
            if res.ok:
                self._post(user_id, p["source_pocket"], "debit", p["total_debit"], aid, f"{p['purpose']} ({LABEL})")
                if p["destination_pocket"]:
                    self._post(user_id, p["destination_pocket"], "credit", p["amount"], aid, f"{p['purpose']} ({LABEL})")
                act.update(status="success", reference=res.reference)
                self._log(user_id, "action_success", action_id=aid, reference=res.reference)
            else:
                act.update(status="failed", failure_reason=res.reason)
                self._log(user_id, "action_failed", action_id=aid, reason=res.reason)
            return dict(act)

    def history(self, user_id: str, limit: int = 50) -> list[dict]:
        return [e for e in reversed(self.store.entries) if e["user_id"] == user_id][:limit]
