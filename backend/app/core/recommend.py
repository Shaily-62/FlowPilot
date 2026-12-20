"""Recommendation engine: turns calculated results into stored, explainable recommendations.
Each one keeps reason, evidence, confidence, timestamp and status. Recommendations never execute anything."""
from __future__ import annotations
import uuid
from datetime import datetime, timezone
from .money import fmt_inr

STATUSES = ("new", "viewed", "accepted", "dismissed", "done")


def _rec(persona, type_, title, reason, evidence, confidence, source, action=None):
    return dict(recommendation_id=str(uuid.uuid4()), persona=persona, type=type_, title=title, reason=reason, evidence=list(evidence),
                confidence=round(float(confidence), 2), source=source, suggested_action=action, status="new",
                created_at=datetime.now(timezone.utc).isoformat())


def from_reconciliation(recon: dict) -> list[dict]:
    out = []
    for it in recon["items"]:
        if it["status"] == "short":
            out.append(_rec("merchant", "settlement_difference", f"Settlement {it['settlement_ref']} is {fmt_inr(abs(it['difference']))} lower than expected",
                            "The received amount is below sales minus the fee shown on the statement.", it["evidence"], it["confidence"], "reconciliation",
                            dict(type="review_settlement", ref=it["settlement_ref"])))
        elif it["status"] == "missing_settlement":
            out.append(_rec("merchant", "missing_settlement", f"No settlement found for sales on {it['sales_dates'][0]}", "Sales have no matching credit after the usual wait.",
                            it["evidence"], it["confidence"], "reconciliation", dict(type="check_statement", dates=it["sales_dates"])))
        elif it["status"] in ("duplicate_settlement", "unmatched_settlement", "needs_review", "excess"):
            out.append(_rec("merchant", it["status"], f"Review settlement {it['settlement_ref']}", it["status"].replace("_", " ").capitalize() + ".", it["evidence"],
                            it["confidence"], "reconciliation", dict(type="review_settlement", ref=it["settlement_ref"])))
    return out


def from_cashflow(alert: dict | None, plan: list[dict]) -> list[dict]:
    out = []
    if alert:
        out.append(_rec("merchant", "buffer_alert", "Wallet balance is below your safety buffer" if alert["kind"] == "already_below_buffer" else "Upcoming payments may take you below your buffer",
                        alert["message"], [f"Lowest projected balance ₹{alert['lowest_balance']:,.0f} on {alert['lowest_date']}."], 0.75, "cashflow_planner"))
    for p in plan:
        if p["buffer_breach"]:
            out.append(_rec("merchant", "payout_shortfall", f"{p['payee']} ₹{p['amount']:,.0f}: not fully affordable on the due date", p["option"] or "", p["evidence"], 0.7,
                            "cashflow_planner", dict(type="review_payout_plan", payable_id=p["payable_id"], safe_part_payment=p["safe_part_payment"])))
        elif p["shift_days"]:
            out.append(_rec("merchant", "payout_timing", f"Pay {p['payee']} on {p['recommended_date']}", f"Within the usual grace period; keeps your balance above the buffer.",
                            p["evidence"], 0.7, "cashflow_planner", dict(type="review_payout_plan", payable_id=p["payable_id"])))
    return out


def from_savings(plan: dict, goal_name: str) -> list[dict]:
    if plan["warnings"] and plan["recommended_monthly"] == 0:
        return [_rec("gig", "savings_pause", "Hold off on saving for now", plan["warnings"][0], plan["steps"], 0.85, "savings_planner")]
    amt = plan["recommended_monthly"]
    return [_rec("gig", "goal_contribution", f"Save ₹{amt:,.0f} a month for {goal_name}",
                 "This is what is left after essentials and your emergency reserve." + (" It meets your target date." if plan["on_track"] else " It is below what your date needs."),
                 plan["steps"] + plan["warnings"], 0.8 if plan["on_track"] else 0.65, "savings_planner",
                 dict(type="review_wallet_allocation", amount=amt))] if amt > 0 else []


def from_anomalies(findings: list[dict], persona: str = "merchant") -> list[dict]:
    return [_rec(persona, "unusual_transaction", f"Unusual {f['category']} entry on {f['date']}: ₹{f['amount']:,.0f}", "Different from your usual pattern. Worth a look.",
                 f["reasons"], 0.6, "anomaly_detection", dict(type="review_anomaly", index=f["index"])) for f in findings]
