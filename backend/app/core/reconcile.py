"""Deterministic settlement reconciliation with evidence.
Matching order: (1) transaction IDs listed on the settlement, (2) sales-date window using a settlement lag.
Differences are reported with evidence. They are never labelled as loss or fraud."""
from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from .money import fmt_inr, q2

OK_STATUS = {"success", None}


@dataclass(frozen=True)
class ReconConfig:
    tolerance: Decimal = Decimal("1.00")        # absolute tolerance in rupees
    tolerance_pct: Decimal = Decimal("0.001")   # or this share of expected net, whichever is larger
    lag_days: int = 1                           # normal gap between sales date and settlement date
    window_days: int = 1                        # extra days either side when matching by date
    missing_grace_days: int = 2                 # days after the expected settlement before calling it missing
    fee_rate: Decimal | None = None             # only used if a settlement has no fee; flagged as an assumption


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v))


def reconcile(sales: list[dict], settlements: list[dict], as_of: date, cfg: ReconConfig = ReconConfig()) -> dict:
    ok_sales = [s for s in sales if s.get("status") in OK_STATUS]
    by_id = {s["txn_id"]: s for s in ok_sales}
    by_date: dict[date, list[dict]] = defaultdict(list)
    for s in ok_sales:
        by_date[_d(s["date"])].append(s)
    used: set[str] = set()
    items: list[dict] = []
    seen_utr: set[str] = set()

    for st in sorted(settlements, key=lambda x: (str(x["settlement_date"]), str(x.get("utr") or x.get("settlement_id") or ""))):
        ref = st.get("utr") or st.get("settlement_id") or f"row{st.get('row_number', '?')}"
        sdate = _d(st["settlement_date"])
        received = q2(st["net_amount"])
        base = dict(settlement_ref=ref, settlement_date=sdate.isoformat(), received_net=received, review_status="pending")
        if ref in seen_utr:
            items.append(dict(base, status="duplicate_settlement", confidence=0.95, sales_gross=None, expected_net=None, difference=None,
                              matched_txn_ids=[], unmatched_txn_ids=[], sales_dates=[],
                              evidence=[f"Reference {ref} appears more than once. The repeat is excluded from matching and needs review."]))
            continue
        seen_utr.add(ref)

        linked, method, evidence, unknown_ids = [], None, [], []
        if st.get("txn_ids"):
            for tid in st["txn_ids"]:
                s = by_id.get(tid)
                if s is None:
                    unknown_ids.append(tid)
                elif tid in used:
                    evidence.append(f"Transaction {tid} was already matched to another settlement.")
                else:
                    linked.append(s)
            method = "transaction_ids"
        else:
            if st.get("sales_date"):
                days = [_d(st["sales_date"])]
                method = "sales_date_on_statement"
            else:
                centre = sdate - timedelta(days=cfg.lag_days)
                days = [centre + timedelta(days=k) for k in range(-cfg.window_days, cfg.window_days + 1)]
                method = "date_window"
            for dd in days:
                linked += [s for s in by_date.get(dd, []) if s["txn_id"] not in used]
        if not linked:
            items.append(dict(base, status="unmatched_settlement", confidence=0.0, sales_gross=None, expected_net=None, difference=None,
                              matched_txn_ids=[], unmatched_txn_ids=unknown_ids, sales_dates=[],
                              evidence=[f"No sales records match this settlement of {fmt_inr(received)} by {method.replace('_', ' ')}."]
                              + ([f"Listed transaction IDs not found in your sales: {', '.join(unknown_ids)}"] if unknown_ids else [])))
            continue

        used.update(s["txn_id"] for s in linked)
        sales_gross = q2(sum((q2(s["amount"]) for s in linked), Decimal(0)))
        fee, tax = st.get("fee"), st.get("tax")
        assumptions = []
        if fee is None and cfg.fee_rate is not None:
            fee = q2(sales_gross * cfg.fee_rate)
            assumptions.append(f"Fee not on statement; assumed {cfg.fee_rate * 100:.2f}% = {fmt_inr(fee)}.")
        if fee is None:
            items.append(dict(base, status="needs_review", confidence=0.4, sales_gross=sales_gross, expected_net=None, difference=None,
                              matched_txn_ids=[s["txn_id"] for s in linked], unmatched_txn_ids=unknown_ids,
                              sales_dates=sorted({str(s["date"]) for s in linked}),
                              evidence=[f"Sales {fmt_inr(sales_gross)}; received {fmt_inr(received)}. The statement has no fee, so expected net cannot be calculated without assuming one."]))
            continue
        tax = q2(tax or 0)
        expected = q2(sales_gross - fee - tax)
        diff = q2(received - expected)
        tol = max(cfg.tolerance, q2(abs(expected) * cfg.tolerance_pct))
        ev = [f"Sales {fmt_inr(sales_gross)} − fee {fmt_inr(fee)}" + (f" − tax {fmt_inr(tax)}" if tax else "") + f" = expected {fmt_inr(expected)}.",
              f"Received on statement: {fmt_inr(received)}. Difference: {fmt_inr(diff)}."] + assumptions
        if st.get("gross_amount") is not None and q2(st["gross_amount"]) != sales_gross:
            ev.append(f"Statement gross {fmt_inr(st['gross_amount'])} differs from your matched sales {fmt_inr(sales_gross)}.")
        if unknown_ids:
            ev.append(f"Statement lists {len(unknown_ids)} transaction ID(s) not in your sales: {', '.join(unknown_ids)}.")
        if abs(diff) <= tol:
            status = "matched" if method == "transaction_ids" and not unknown_ids else "probable"
            conf = 0.99 if status == "matched" else 0.8
        else:
            status = "short" if diff < 0 else "excess"
            conf = 0.9 if method == "transaction_ids" else 0.6
            ev.append("This is a difference to investigate, not a conclusion about loss or error. Check refunds or chargebacks in the period, "
                      "amounts held by the processor, and whether every transaction is in the statement.")
        items.append(dict(base, status=status, confidence=conf, sales_gross=sales_gross, expected_net=expected, difference=diff,
                          matched_txn_ids=[s["txn_id"] for s in linked], unmatched_txn_ids=unknown_ids,
                          sales_dates=sorted({str(s["date"]) for s in linked}), evidence=ev))

    # sales days with no settlement at all
    settled_days = {d for it in items for d in it.get("sales_dates", [])}
    for dd in sorted(by_date):
        if dd.isoformat() in settled_days:
            continue
        left = [s for s in by_date[dd] if s["txn_id"] not in used]
        if not left:
            continue
        due = dd + timedelta(days=cfg.lag_days + cfg.window_days + cfg.missing_grace_days)
        if due >= as_of:
            continue
        gross = q2(sum((q2(s["amount"]) for s in left), Decimal(0)))
        items.append(dict(settlement_ref=None, settlement_date=None, received_net=Decimal("0.00"), review_status="pending", status="missing_settlement",
                          confidence=0.7, sales_gross=gross, expected_net=None, difference=None, matched_txn_ids=[], unmatched_txn_ids=[s["txn_id"] for s in left],
                          sales_dates=[dd.isoformat()],
                          evidence=[f"Sales of {fmt_inr(gross)} on {dd.isoformat()} ({len(left)} transactions) have no settlement by {due.isoformat()}. "
                                    "It may still be in transit or listed in a statement you have not uploaded."]))
    counts: dict[str, int] = defaultdict(int)
    for it in items:
        counts[it["status"]] += 1
    issues = [it for it in items if it["status"] not in ("matched", "probable")]
    return dict(as_of=as_of.isoformat(), items=items, summary=dict(
        settlements=len(settlements), counts=dict(counts), issues=len(issues),
        net_difference=q2(sum((it["difference"] for it in items if it["difference"] is not None), Decimal(0)))))
