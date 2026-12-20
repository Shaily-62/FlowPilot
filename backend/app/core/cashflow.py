"""Merchant cash-flow projection and payout planner. Deterministic constraint checks; never transfers money."""
from __future__ import annotations
from datetime import date, timedelta

GRACE_DAYS = {"rent": 3, "supplier": 2, "salary": 0, "other": 1}


def project(start_balance: float, inflows: dict[str, float], payables: list[dict], buffer: float, start: date, days: int) -> dict:
    """Day-by-day balance if every pending payable is paid on its due date. Inflows = {iso date: amount}."""
    rows, bal, first_breach = [], float(start_balance), None
    pend = [p for p in payables if p.get("status", "pending") == "pending"]
    for i in range(days):
        d = (start + timedelta(days=i)).isoformat()
        inc = float(inflows.get(d, 0.0))
        due = [p for p in pend if p["due_date"] == d]
        out = sum(float(p["amount"]) for p in due)
        bal += inc - out
        rows.append(dict(date=d, inflow=round(inc, 2), outflow=round(out, 2), balance=round(bal, 2), payables=[p["payee"] for p in due]))
        if first_breach is None and bal < buffer:
            first_breach = rows[-1]
    low = min(rows, key=lambda r: r["balance"]) if rows else None
    alert = None
    if first_breach:
        already = float(start_balance) < buffer
        who = f" after paying {', '.join(first_breach['payables'])}" if first_breach["payables"] else ""
        alert = dict(kind="already_below_buffer" if already and not first_breach["payables"] else "projected_breach",
                     date=first_breach["date"], balance=first_breach["balance"], buffer=buffer,
                     lowest_balance=low["balance"], lowest_date=low["date"],
                     message=(f"Your wallet is already below the ₹{buffer:,.0f} safety buffer (₹{start_balance:,.0f} now)."
                              if already and not first_breach["payables"] else
                              f"Balance is projected to fall to ₹{first_breach['balance']:,.0f} on {first_breach['date']}{who}, below the ₹{buffer:,.0f} buffer."))
    return dict(rows=rows, alert=alert, lowest=low)


def plan_payouts(start_balance: float, inflows: dict[str, float], payables: list[dict], buffer: float, start: date, days: int) -> list[dict]:
    """For each pending payable pick the earliest date inside its grace window that keeps the balance >= buffer
    for all remaining days. If none exists, report the shortfall and the largest part-payment that is safe."""
    dates = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    inc = [float(inflows.get(d, 0.0)) for d in dates]
    out = [0.0] * days

    def min_balance_from(i: int, extra_at: int, extra: float) -> float:
        bal, lo = float(start_balance), float("inf")
        for k in range(days):
            bal += inc[k] - out[k] - (extra if k == extra_at else 0.0)
            if k >= i:
                lo = min(lo, bal)
        return lo

    plan = []
    for p in sorted([x for x in payables if x.get("status", "pending") == "pending"], key=lambda x: x["due_date"]):
        if p["due_date"] not in dates:
            continue
        di, amt = dates.index(p["due_date"]), float(p["amount"])
        grace = GRACE_DAYS.get(p.get("type", "other"), 1)
        window = range(di, min(days, di + grace + 1))
        chosen = next((i for i in window if min_balance_from(i, i, amt) >= buffer), None)
        breach = chosen is None
        if breach:
            chosen = di
            last = window[-1]
            safe_part = max(0.0, min(amt, min_balance_from(last, last, 0.0) - buffer))
            lowest = min_balance_from(chosen, chosen, amt)
            evidence = [f"Paying ₹{amt:,.0f} on {dates[chosen]} leaves a lowest balance of ₹{lowest:,.0f}, below the ₹{buffer:,.0f} buffer.",
                        f"Shortfall against the buffer: ₹{buffer - lowest:,.0f}."]
            option = (f"Pay about ₹{safe_part:,.0f} now and the rest when more sales are credited, or agree a later date with {p['payee']}."
                      if safe_part > 0 else f"No safe part-payment exists in the window. Consider agreeing a later date with {p['payee']}.")
        else:
            lowest = min_balance_from(chosen, chosen, amt)
            evidence = [f"Paying on {dates[chosen]} keeps the lowest projected balance at ₹{lowest:,.0f}, at or above the ₹{buffer:,.0f} buffer."]
            option, safe_part = None, amt
        out[chosen] += amt
        plan.append(dict(payable_id=p.get("payable_id"), payee=p["payee"], type=p.get("type", "other"), amount=amt, due_date=p["due_date"],
                         recommended_date=dates[chosen], shift_days=chosen - di, buffer_breach=breach, lowest_balance=round(lowest, 2),
                         safe_part_payment=round(safe_part, 2) if breach else None, option=option, evidence=evidence,
                         can_pay_now_from_wallet=float(start_balance) >= amt if dates[chosen] == dates[0] else None))
    return plan


def buffer_for(avg_daily_sales: float, days: int = 5) -> float:
    """Default safety buffer: N days of average sales, rounded to ₹100. Configurable per business."""
    return round(avg_daily_sales * days, -2)
