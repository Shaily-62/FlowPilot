"""Question answering over the signed-in user's own data.
Intent routing is rule-based; an optional LLM (Gemini/Groq) may help route unclear questions and phrase explanations.
All numbers come from deterministic services. LLM text is rejected if it contains any number not in the facts.
The assistant is read-only: it cannot change the ledger, approve a payout or execute a payment."""
from __future__ import annotations
import json, os, re
from datetime import date, timedelta
from typing import Protocol
import pandas as pd
from . import analytics as A, savings as S
from .anomaly import detect_unusual
from .money import fmt_inr

MERCHANT_INTENTS = ("profit_period", "sales_change", "pending_settlements", "unusual_expenses")
GIG_INTENTS = ("earnings_period", "safe_savings", "goal_on_track", "income_drop")


class LLMProvider(Protocol):
    name: str
    def complete(self, prompt: str, *, json_mode: bool = False) -> str: ...


class NullProvider:
    name = "none"
    def complete(self, prompt, *, json_mode=False):
        raise RuntimeError("No LLM configured")


class _HttpProvider:
    def __init__(self, api_key: str | None, model: str, timeout: float = 15.0):
        self.api_key, self.model, self.timeout = api_key, model, timeout


class GeminiProvider(_HttpProvider):
    name = "gemini"
    def complete(self, prompt, *, json_mode=False):
        import httpx
        r = httpx.post(f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent", params={"key": self.api_key}, timeout=self.timeout,
                       json=dict(contents=[dict(parts=[dict(text=prompt)])], generationConfig=dict(temperature=0, **({"responseMimeType": "application/json"} if json_mode else {}))))
        r.raise_for_status()
        return r.json()["candidates"][0]["content"]["parts"][0]["text"]


class GroqProvider(_HttpProvider):
    name = "groq"
    def complete(self, prompt, *, json_mode=False):
        import httpx
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions", headers={"Authorization": f"Bearer {self.api_key}"}, timeout=self.timeout,
                       json=dict(model=self.model, temperature=0, messages=[dict(role="user", content=prompt)], **({"response_format": {"type": "json_object"}} if json_mode else {})))
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]


def provider_from_env() -> LLMProvider:
    if os.getenv("GEMINI_API_KEY"):
        return GeminiProvider(os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_MODEL", "gemini-1.5-flash"))
    if os.getenv("GROQ_API_KEY"):
        return GroqProvider(os.getenv("GROQ_API_KEY"), os.getenv("GROQ_MODEL", "llama-3.1-8b-instant"))
    return NullProvider()


# ---------------------------------------------------------------- privacy
def sanitize_text(text: str) -> str:
    """Mask account/phone-like numbers, emails and UPI IDs before any text can leave the backend."""
    t = re.sub(r"[\w.\-]+@[\w.\-]+", "[id]", text or "")
    t = re.sub(r"\b\d{9,}\b", "[number]", t)
    return t[:300]


def _nums(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".").lstrip("0") or "0" for n in re.findall(r"\d[\d,]*\.?\d*", text)}


def numbers_supported(llm_text: str, facts_text: str) -> bool:
    return _nums(llm_text) <= _nums(facts_text)


# ---------------------------------------------------------------- routing
def route(question: str, persona: str) -> dict:
    q = question.lower()
    per = A.resolve_period(q, date.today())  # only to detect presence; real dates are resolved with `today` later
    if persona == "merchant":
        if re.search(r"unusual|abnormal|strange|odd", q): return dict(intent="unusual_expenses", has_period=per is not None)
        if re.search(r"settle|received amount|payout.*(pending|missing)|why .*received", q): return dict(intent="pending_settlements", has_period=per is not None)
        if re.search(r"(sales|revenue).*(fall|fell|drop|down|low|decreas|declin)|why.*(sales|revenue)", q): return dict(intent="sales_change", has_period=per is not None)
        if re.search(r"profit|net cash|how much.*(made|earn)", q): return dict(intent="profit_period", has_period=per is not None)
    else:
        m = re.search(r"(\d{1,3})\s*%", q)
        if m and re.search(r"drop|fall|fell|lower|less|decrease|down", q): return dict(intent="income_drop", pct=float(m.group(1)), has_period=True)
        if re.search(r"on track|reach|buy|afford.*(laptop|bike|phone)|goal", q): return dict(intent="goal_on_track", has_period=True)
        if re.search(r"safely save|can i save|how much.*save|save safely", q): return dict(intent="safe_savings", has_period=True)
        if re.search(r"earn|income|made|payout", q): return dict(intent="earnings_period", has_period=per is not None)
    return dict(intent=None, has_period=per is not None)


def plan_kwargs(data: dict, today: date) -> dict:
    """Inputs for savings.plan_goal built from the user's profile and uploaded earnings."""
    p = data["profile"]
    hist = A.weekly_net(data.get("earnings", []), today)
    income, basis = S.monthly_income_basis(p.get("monthly_income"), hist)
    g = p.get("goal") or {}
    return dict(monthly_income=income, essentials=p["essentials"], goal_target=g.get("target", 0), goal_saved=g.get("saved", 0), target_date=g.get("target_date"), today=today,
                existing_savings=p.get("existing_savings", 0), reserve_months=p.get("reserve_months", 3), income_basis=basis)


class Assistant:
    def __init__(self, data: dict, llm: LLMProvider | None = None):
        self.data, self.llm = data, llm or NullProvider()

    def answer(self, question: str, persona: str, today: date) -> dict:
        r = route(question, persona)
        used_llm = False
        if r["intent"] is None and not isinstance(self.llm, NullProvider):
            r, used_llm = self._llm_route(question, persona, r), True
        if r["intent"] is None:
            return self._clarify("I can answer questions about " + ("profit, sales changes, pending settlements and unusual expenses." if persona == "merchant"
                                 else "your earnings, safe savings, goal progress and what-if income drops.") + " Which would you like?", r)
        out = getattr(self, "_" + r["intent"])(question, today, r)
        if out.get("needs_clarification"):
            return out
        out.update(intent=r["intent"], llm_routing=used_llm, source="deterministic")
        if not isinstance(self.llm, NullProvider):
            out = self._maybe_phrase(out)
        return out

    # -- LLM helpers (optional, validated)
    def _llm_route(self, question, persona, fallback):
        intents = MERCHANT_INTENTS if persona == "merchant" else GIG_INTENTS
        try:
            raw = self.llm.complete(f"Classify the question into one of {list(intents)} or null. Reply JSON {{\"intent\": ...}}. Question: {sanitize_text(question)}", json_mode=True)
            intent = json.loads(raw).get("intent")
            return dict(fallback, intent=intent) if intent in intents else fallback
        except Exception:
            return fallback

    def _maybe_phrase(self, out):
        try:
            facts = out["answer"] + " " + " ".join(out["calculation"])
            txt = self.llm.complete("Rewrite this in simple, friendly English in under 80 words. Do not add or change any number or fact.\n" + facts).strip()
            if txt and numbers_supported(txt, facts + " " + out["period"]):
                return dict(out, answer_simple=txt, source="deterministic+llm_phrasing")
        except Exception:
            pass
        return out

    def _clarify(self, msg, r):
        return dict(answer=msg, needs_clarification=True, intent=r.get("intent"), period=None, calculation=[], assumptions=[], source="deterministic")

    # -- merchant tools
    def _period_or_ask(self, question, today, r, what):
        per = A.resolve_period(question, today)
        return per, (None if per else self._clarify(f"Which period should I use for {what}? For example: today, this week, last week, this month or last month.", r))

    def _profit_period(self, question, today, r):
        per, ask = self._period_or_ask(question, today, r, "profit")
        if ask: return ask
        m = A.merchant_period(self.data["sales"], self.data["expenses"], per["start"], per["end"])
        return dict(answer=f"For {per['label']}, your net cash flow is {fmt_inr(m['net_cash_flow'])} (net sales {fmt_inr(m['net_sales'])} minus recorded expenses {fmt_inr(m['expenses'])}).",
                    period=f"{m['start']} to {m['end']}",
                    calculation=[f"Gross sales {fmt_inr(m['gross_revenue'])} from {m['transactions']} successful transactions", f"− refunds {fmt_inr(m['refunds'])} = net sales {fmt_inr(m['net_sales'])}",
                                 f"− expenses {fmt_inr(m['expenses'])} ({m['expense_records']} records) = {fmt_inr(m['net_cash_flow'])}"],
                    assumptions=["This is net cash flow, not accounting profit: it leaves out payment fees, tax and any expense you have not recorded."], data=m)

    def _sales_change(self, question, today, r):
        per = A.resolve_period(question, today) or A.resolve_period("this week", today)
        e = A.explain_sales_change(self.data["sales"], per["start"], per["end"])
        c, p = e["current"], e["previous"]
        direction = "fell" if e["revenue_change"] < 0 else "rose"
        return dict(answer=f"Sales {direction} by {fmt_inr(abs(e['revenue_change']))}: {fmt_inr(c['gross_revenue'])} for {per['label']} vs {fmt_inr(p['gross_revenue'])} for the previous {(per['end'] - per['start']).days + 1} days. "
                           f"Volume effect {fmt_inr(e['volume_effect'])}, average-sale effect {fmt_inr(e['ticket_effect'])}.",
                    period=f"{c['start']} to {c['end']} vs {e['previous_period'][0]} to {e['previous_period'][1]}",
                    calculation=[f"Volume effect = ({c['transactions']} − {p['transactions']}) × previous average sale {fmt_inr(p['avg_ticket'])} = {fmt_inr(e['volume_effect'])}",
                                 f"Average-sale effect = total change {fmt_inr(e['revenue_change'])} − volume effect = {fmt_inr(e['ticket_effect'])}",
                                 f"Days with sales: {e['days_with_sales'][0]} vs {e['days_with_sales'][1]}"],
                    assumptions=["This shows what changed, not why. Closures, festivals, weather or stock-outs are not in the data."], data=e)

    def _pending_settlements(self, question, today, r):
        rec = self.data.get("recon")
        if rec is None:
            return self._clarify("Upload a sales file and a settlement statement first so I can compare them.", r)
        issues = [i for i in rec["items"] if i["status"] not in ("matched", "probable")]
        if not issues:
            return dict(answer="All settlements in the uploaded statements match your sales within tolerance.", period=f"as of {rec['as_of']}", calculation=[], assumptions=[], data=rec["summary"])
        top = issues[0]
        lines = [f"{i['settlement_ref'] or i['sales_dates'][0]}: {i['status'].replace('_', ' ')}" + (f", difference {fmt_inr(i['difference'])}" if i["difference"] is not None else "") for i in issues[:6]]
        return dict(answer=f"{len(issues)} settlement item(s) need attention. Largest evidence: " + top["evidence"][1 if len(top["evidence"]) > 1 else 0], period=f"as of {rec['as_of']}",
                    calculation=top["evidence"][:2] + lines, assumptions=["Differences are shown with evidence; they are not treated as loss or fraud."], data=dict(issues=len(issues)))

    def _unusual_expenses(self, question, today, r):
        df = pd.DataFrame([dict(date=e["date"], amount=float(e["amount"]), category=e.get("category") or "uncategorised") for e in self.data["expenses"]])
        f = detect_unusual(df) if len(df) else []
        if not f:
            return dict(answer="No unusual expenses found compared with your own history.", period="all uploaded expenses", calculation=[f"{len(df)} expense records checked"], assumptions=["Needs at least 20 records to compare."], data=[])
        return dict(answer=f"{len(f)} expense(s) look unusual compared with your history. Biggest: {fmt_inr(f[0]['amount'])} on {f[0]['date']}. {f[0]['reasons'][0]}", period="all uploaded expenses",
                    calculation=[x["reasons"][0] for x in f[:5]], assumptions=["Unusual does not mean wrong or fraudulent. Please review each one."], data=f)

    # -- gig tools
    def _earnings_period(self, question, today, r):
        per, ask = self._period_or_ask(question, today, r, "your earnings")
        if ask: return ask
        g = A.gig_period(self.data["earnings"], per["start"], per["end"])
        return dict(answer=f"For {per['label']} you earned {fmt_inr(g['net'])} over {g['days_worked']} working day(s).", period=f"{g['start']} to {g['end']}",
                    calculation=[f"Gross {fmt_inr(g['gross'])} + incentives {fmt_inr(g['incentives'])} − deductions {fmt_inr(g['deductions'])} = {fmt_inr(g['net'])} (net figures used where the statement has them)"],
                    assumptions=["Only earnings you have uploaded or entered are counted."], data=g)

    def _plan_kwargs(self, today):
        return plan_kwargs(self.data, today)

    def _safe_savings(self, question, today, r):
        pl = S.plan_goal(**self._plan_kwargs(today))
        return dict(answer=f"You can safely set aside about {fmt_inr(pl['capacity_monthly'])} a month after essentials and your emergency reserve.", period="monthly, based on recent income",
                    calculation=pl["steps"], assumptions=pl["assumptions"], data=pl)

    def _goal_on_track(self, question, today, r):
        kw = self._plan_kwargs(today)
        if not kw["goal_target"]:
            return self._clarify("Set a goal with a target amount and date first, then I can check if you are on track.", r)
        pl = S.plan_goal(**kw)
        ans = (f"Yes, you are on track: {fmt_inr(pl['recommended_monthly'])} a month reaches the goal in about {pl['months_to_goal']} month(s)." if pl["on_track"]
               else f"Not yet: your date needs {fmt_inr(pl['required_monthly'] or 0)} a month but only {fmt_inr(pl['capacity_monthly'])} is safe. At {fmt_inr(pl['recommended_monthly'])} a month it takes about {pl['months_to_goal']} month(s).")
        return dict(answer=ans, period="based on recent income", calculation=pl["steps"], assumptions=pl["assumptions"], data=pl)

    def _income_drop(self, question, today, r):
        kw = self._plan_kwargs(today); kw.pop("reserve_months", None)
        sc = S.income_drop_scenario(r["pct"], **kw, reserve_months=self.data["profile"].get("reserve_months", 3))
        b, s = sc["base"], sc["stressed"]
        return dict(answer=f"If income drops {r['pct']:.0f}%, money available for goals goes from {fmt_inr(b['capacity_monthly'])} to {fmt_inr(s['capacity_monthly'])} a month. Essentials stay covered first.",
                    period="monthly what-if", calculation=["Base: " + b["steps"][2]] + ["Stressed: " + s["steps"][0], "Stressed: " + s["steps"][2]], assumptions=["Essentials are assumed unchanged; the reserve is recalculated."], data=sc)
