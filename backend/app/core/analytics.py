"""Deterministic metrics. These are the only source of financial totals; the LLM never calculates them."""
from __future__ import annotations
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from .money import q2

ZERO = Decimal(0)


def _d(v) -> date:
    return v if isinstance(v, date) else date.fromisoformat(str(v)[:10])


def resolve_period(text: str, today: date) -> dict | None:
    t = text.lower()
    mon = today - timedelta(days=today.weekday())
    if "yesterday" in t:
        d = today - timedelta(days=1); return dict(start=d, end=d, label="yesterday")
    if "today" in t:
        return dict(start=today, end=today, label="today")
    if "last week" in t or "previous week" in t:
        return dict(start=mon - timedelta(days=7), end=mon - timedelta(days=1), label="last week (Mon–Sun)")
    if "this week" in t or "week" in t and "last" not in t:
        return dict(start=mon, end=today, label="this week (Mon to today)")
    if "last month" in t or "previous month" in t:
        end = today.replace(day=1) - timedelta(days=1)
        return dict(start=end.replace(day=1), end=end, label=f"last month ({end:%b %Y})")
    if "this month" in t or "month" in t:
        return dict(start=today.replace(day=1), end=today, label=f"this month ({today:%b %Y}, 1st to today)")
    m = re.search(r"last (\d+) days", t)
    if m:
        n = int(m.group(1)); return dict(start=today - timedelta(days=n - 1), end=today, label=f"last {n} days")
    return None


def _in(rows, key, start, end):
    return [r for r in rows if start <= _d(r[key]) <= end]


def merchant_period(sales: list[dict], expenses: list[dict], start: date, end: date) -> dict:
    s = _in(sales, "date", start, end)
    ok = [r for r in s if r.get("status") in ("success", None)]
    refunds = [r for r in s if r.get("status") == "refund"]
    revenue = q2(sum((q2(r["amount"]) for r in ok), ZERO))
    ref = q2(sum((q2(r["amount"]) for r in refunds), ZERO))
    exp = _in(expenses, "date", start, end)
    exp_total = q2(sum((q2(r["amount"]) for r in exp), ZERO))
    by_method, by_cat = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    for r in ok:
        by_method[r.get("payment_method") or "unknown"] += q2(r["amount"])
    for r in exp:
        by_cat[r.get("category") or "uncategorised"] += q2(r["amount"])
    net_sales = q2(revenue - ref)
    return dict(start=start.isoformat(), end=end.isoformat(), gross_revenue=revenue, refunds=ref, net_sales=net_sales, expenses=exp_total,
                net_cash_flow=q2(net_sales - exp_total), transactions=len(ok), avg_ticket=q2(revenue / len(ok)) if ok else ZERO,
                days_with_sales=len({_d(r["date"]) for r in ok}), payment_methods={k: q2(v) for k, v in by_method.items()},
                expense_categories={k: q2(v) for k, v in by_cat.items()}, expense_records=len(exp))


def explain_sales_change(sales: list[dict], start: date, end: date) -> dict:
    """Compare a period with the preceding period of equal length. Volume + ticket effects add up exactly to the revenue change."""
    n = (end - start).days + 1
    pstart, pend = start - timedelta(days=n), start - timedelta(days=1)
    cur, prev = merchant_period(sales, [], start, end), merchant_period(sales, [], pstart, pend)
    n1, n0, a1, a0 = cur["transactions"], prev["transactions"], cur["avg_ticket"], prev["avg_ticket"]
    delta = q2(cur["gross_revenue"] - prev["gross_revenue"])
    vol = q2((n1 - n0) * a0)
    tick = q2(delta - vol)
    return dict(current=cur, previous=prev, revenue_change=delta, volume_effect=vol, ticket_effect=tick,
                days_with_sales=(cur["days_with_sales"], prev["days_with_sales"]), previous_period=(pstart.isoformat(), pend.isoformat()))


def gig_period(earnings: list[dict], start: date, end: date) -> dict:
    rows = _in(earnings, "date", start, end)
    gross = sum((q2(r["gross_amount"]) for r in rows), ZERO)
    inc = sum((q2(r.get("incentive") or 0) for r in rows), ZERO)
    ded = sum((q2(r.get("deduction") or 0) for r in rows), ZERO)
    net = sum((q2(r["net_amount"]) if r.get("net_amount") is not None else q2(r["gross_amount"]) + q2(r.get("incentive") or 0) - q2(r.get("deduction") or 0) for r in rows), ZERO)
    days = len({_d(r["date"]) for r in rows})
    return dict(start=start.isoformat(), end=end.isoformat(), gross=q2(gross), incentives=q2(inc), deductions=q2(ded), net=q2(net), days_worked=days,
                avg_per_day_worked=q2(net / days) if days else ZERO, records=len(rows))


def weekly_net(earnings: list[dict], end: date, weeks: int = 12) -> list[float]:
    """Net earnings per Mon-Sun week, oldest first, for the `weeks` full weeks before the week containing `end`."""
    mon = end - timedelta(days=end.weekday())
    out = []
    for k in range(weeks, 0, -1):
        s = mon - timedelta(days=7 * k)
        out.append(float(gig_period(earnings, s, s + timedelta(days=6))["net"]))
    first = min((_d(r["date"]) for r in earnings), default=None)
    if first:
        while out and out[0] == 0 and (mon - timedelta(days=7 * weeks)) < first - timedelta(days=6):
            out.pop(0); weeks -= 1
    return out
