"""Gig-worker savings planner. Deterministic and explainable; no ML, no LLM.
Rule: essentials and the emergency-reserve allocation come first. Only what is left can go to a goal."""
from __future__ import annotations
import math
from datetime import date
from statistics import mean, pstdev
import numpy as np

WEEKS_PER_MONTH = 52 / 12


def income_stats(weekly_incomes: list[float]) -> dict:
    """Variability summary of weekly income (oldest first)."""
    w = [float(x) for x in weekly_incomes]
    if not w:
        return dict(weeks=0, mean=0.0, p25=0.0, cv=0.0, trend_per_week=0.0, volatility="unknown")
    m = mean(w)
    cv = pstdev(w) / m if m > 0 and len(w) > 1 else 0.0
    slope = float(np.polyfit(np.arange(len(w)), w, 1)[0]) if len(w) >= 4 else 0.0
    return dict(weeks=len(w), mean=round(m, 2), p25=round(float(np.percentile(w, 25)), 2), cv=round(cv, 3),
                trend_per_week=round(slope, 2), volatility="high" if cv > 0.3 else "moderate" if cv > 0.15 else "low")


def monthly_income_basis(stated_monthly: float | None, weekly_history: list[float] | None) -> tuple[float, str]:
    """Choose a prudent monthly income. With history and high variability use the lean (25th percentile) week."""
    if weekly_history and len(weekly_history) >= 4:
        s = income_stats(weekly_history)
        base = s["p25"] if s["volatility"] == "high" else s["mean"]
        label = ("lean-week income (25th percentile) because your weekly income varies a lot" if s["volatility"] == "high"
                 else "your average weekly income")
        return round(base * WEEKS_PER_MONTH, 2), f"{label} × {WEEKS_PER_MONTH:.2f} weeks per month"
    if stated_monthly is not None:
        return float(stated_monthly), "your stated monthly income (no earnings history yet)"
    raise ValueError("Provide a monthly income estimate or at least 4 weeks of earnings.")


def default_reserve_allocation(income: float, essentials: float, existing_savings: float, reserve_months: float) -> float:
    """25% of surplus until the emergency reserve (reserve_months × essentials) is funded by existing savings."""
    target = reserve_months * essentials
    if existing_savings >= target:
        return 0.0
    return round(min(max(0.0, income - essentials) * 0.25, target - existing_savings), 2)


def plan_goal(*, monthly_income: float, essentials: float, goal_target: float, goal_saved: float = 0.0,
              target_date: date | None = None, today: date | None = None, existing_savings: float = 0.0,
              reserve_months: float = 3.0, reserve_allocation: float | None = None, income_basis: str = "your stated monthly income") -> dict:
    """Return capacity, required and recommended monthly contributions, timeline and the calculation steps."""
    for name, v in (("monthly_income", monthly_income), ("essentials", essentials), ("goal_target", goal_target)):
        if v is None or v < 0:
            raise ValueError(f"{name} must be zero or more")
    reserve = default_reserve_allocation(monthly_income, essentials, existing_savings, reserve_months) if reserve_allocation is None else float(reserve_allocation)
    surplus = monthly_income - essentials
    capacity = max(0.0, surplus - reserve)
    remaining = max(0.0, goal_target - goal_saved)
    steps = [f"Monthly income used: ₹{monthly_income:,.0f} ({income_basis}).",
             f"Essential expenses: ₹{essentials:,.0f}. Left after essentials: ₹{surplus:,.0f}.",
             f"Emergency reserve allocation: ₹{reserve:,.0f}. Available for goals: ₹{capacity:,.0f} per month.",
             f"Still needed for the goal: ₹{goal_target:,.0f} − ₹{goal_saved:,.0f} saved = ₹{remaining:,.0f}."]
    warnings = []
    if surplus < 0:
        warnings.append("Essential expenses are higher than the income used. Do not save toward goals now; review expenses or income first.")
    elif capacity == 0:
        warnings.append("After essentials and the reserve there is nothing safe to put toward the goal this month.")
    months_left = None
    required = None
    if target_date and today:
        months_left = max(1, math.ceil(((target_date - today).days) / 30.44)) if target_date > today else 0
        if months_left == 0:
            warnings.append("The target date has passed. Choose a new date.")
        else:
            required = round(remaining / months_left, 2)
            steps.append(f"To finish by {target_date:%d %b %Y} ({months_left} months): ₹{remaining:,.0f} ÷ {months_left} = ₹{required:,.0f} per month.")
    recommended = capacity if required is None else min(capacity, required)
    recommended = round(recommended, 2)
    months_to_goal = math.ceil(remaining / recommended) if recommended > 0 and remaining > 0 else (0 if remaining == 0 else None)
    on_track = remaining == 0 or (required is not None and capacity >= required - 0.5)
    if remaining > 0 and recommended > 0:
        steps.append(f"Recommended contribution: ₹{recommended:,.0f} per month, reaching the goal in about {months_to_goal} month(s).")
    shortfall = round(max(0.0, (required or 0) - capacity), 2)
    if required is not None and shortfall > 0:
        warnings.append(f"The date needs ₹{required:,.0f} a month but only ₹{capacity:,.0f} is safe. Extend the date or lower the target; we will not take from essentials.")
    return dict(monthly_income=round(monthly_income, 2), essentials=round(essentials, 2), reserve_allocation=round(reserve, 2),
                capacity_monthly=round(capacity, 2), remaining=round(remaining, 2), required_monthly=required, recommended_monthly=recommended,
                months_to_goal=months_to_goal, on_track=on_track, shortfall_monthly=shortfall, warnings=warnings, steps=steps,
                assumptions=["Demo/synthetic figures unless you entered your own.", "Contributions are suggestions; nothing is moved without your confirmation."])


def income_drop_scenario(pct: float, **kw) -> dict:
    """What happens if income falls by pct (e.g. 20)? Same rules, lower income; essentials unchanged."""
    if not 0 <= pct <= 100:
        raise ValueError("pct must be between 0 and 100")
    base = plan_goal(**kw)
    kw2 = dict(kw, monthly_income=kw["monthly_income"] * (1 - pct / 100), reserve_allocation=None)
    stressed = plan_goal(**kw2)
    return dict(drop_pct=pct, base=base, stressed=stressed,
                change_in_capacity=round(stressed["capacity_monthly"] - base["capacity_monthly"], 2))


def adapt_contribution(recommended: float, expected_income: float, actual_income: float, essentials_period: float) -> dict:
    """Scale a period's contribution to what was actually earned; pause if essentials are not covered."""
    if actual_income <= essentials_period:
        return dict(amount=0.0, reason="This period's income did not cover essentials, so saving is paused. No catch-up is required.")
    ratio = min(1.0, (actual_income - essentials_period) / max(1.0, expected_income - essentials_period))
    amt = round(recommended * ratio, 2)
    return dict(amount=amt, reason=f"Income after essentials was {ratio * 100:.0f}% of plan, so the contribution is scaled to ₹{amt:,.0f}.")
