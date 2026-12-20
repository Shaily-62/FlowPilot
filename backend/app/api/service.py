"""Application services behind the HTTP routes. Pure Python (no FastAPI import) so they are unit-tested offline.
Every function takes the verified user; data is looked up by that user's id only."""
from __future__ import annotations
import hashlib, uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import numpy as np, pandas as pd
from ..core import analytics as A, cashflow as C, forecast as F, ingest as I, recommend as R, savings as S, synth
from ..core.anomaly import detect_unusual
from ..core.assistant import Assistant, plan_kwargs, provider_from_env, sanitize_text
from ..core.reconcile import reconcile as run_reconcile
from ..core.wallet import WalletError, ConflictError
from .state import AppState, today


class ServiceError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def clean(o):
    """Make results JSON-safe: Decimal/date/numpy -> plain types."""
    if isinstance(o, Decimal): return float(o)
    if isinstance(o, (date, datetime)): return o.isoformat()
    if isinstance(o, (np.integer,)): return int(o)
    if isinstance(o, (np.floating,)): return float(o)
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple, set)): return [clean(v) for v in o]
    return o


def _need(user, role):
    if user.role != role:
        raise ServiceError(403, "forbidden", "This area is not available for your account type.")


# ------------------------------------------------------------------ onboarding
def onboard(state: AppState, user, body: dict) -> dict:
    ud = state.get(user)
    if user.role == "merchant":
        if body.get("category") not in ("grocery", "retail", "restaurant", "tailoring", "services", "other"):
            raise ServiceError(422, "invalid_category", "Choose a business category from the list.")
        if not str(body.get("business_name", "")).strip():
            raise ServiceError(422, "missing_name", "Enter your business name.")
        ud.profile = dict(business_name=body["business_name"].strip()[:120], category=body["category"], size=body.get("size"), approx_monthly_sales=body.get("approx_monthly_sales"),
                          language=body.get("language", "en"))
        ud.buffer = float(body.get("safety_buffer") or 0)
    elif user.role == "gig":
        for k in ("essentials",):
            if body.get(k) is None or float(body[k]) < 0:
                raise ServiceError(422, "invalid_essentials", "Enter your monthly essential expenses (zero or more).")
        goal = body.get("goal") or {}
        if goal and float(goal.get("target", 0)) <= 0:
            raise ServiceError(422, "invalid_goal", "Goal target must be greater than zero.")
        td = goal.get("target_date")
        ud.profile = dict(name=body.get("name", user.name), work_category=body.get("work_category", "other"), platform=body.get("platform"), monthly_income=body.get("monthly_income"),
                          essentials=float(body["essentials"]), existing_savings=float(body.get("existing_savings", 0)), reserve_months=float(body.get("reserve_months", 3)),
                          language=body.get("language", "en"),
                          goal=dict(name=goal.get("name", "My goal"), target=float(goal.get("target", 0)), saved=float(goal.get("saved", 0)), target_date=date.fromisoformat(td) if td else None) if goal else {})
    else:
        raise ServiceError(403, "forbidden", "Partner accounts do not onboard.")
    ud.onboarded = True
    state.wallet._log(user.user_id, "onboarded", role=user.role)
    return dict(ok=True)


# ------------------------------------------------------------------ uploads
def upload_preview(state: AppState, user, filename: str, data: bytes, doc_type: str | None = None, mapping: dict | None = None) -> dict:
    if user.role not in ("merchant", "gig"):
        raise ServiceError(403, "forbidden", "Uploads are for merchant and gig-worker accounts.")
    ud = state.get(user)
    try:
        ext = I.validate_upload(filename, data)
        df, warns = I.read_table(data, ext)
        det = I.detect_doc_type(df.columns, user.role)
        dt = doc_type or det["suggested"]
        if dt is None:
            raise ServiceError(422, "choose_document_type", "We could not tell what kind of file this is. Choose a document type.")
        if dt not in I.DOC_TYPES or I.DOC_TYPES[dt]["persona"] not in (user.role, "both"):
            raise ServiceError(422, "wrong_document_type", "That document type is not available for your account type.")
        sha = hashlib.sha256(data).hexdigest()
        if (sha, dt) in ud.file_hashes:
            raise ServiceError(409, "file_already_imported", "This exact file was already imported.")
        mp = mapping or I.suggest_mapping(df.columns, dt)
        prev = I.build_preview(df, dt, mp, file_name=filename, batch_id=str(uuid.uuid4()), existing_keys=ud.keys, parser_warnings=warns)
    except I.NeedsOCR as e:
        raise ServiceError(422, "needs_ocr", str(e))
    except I.FileRejected as e:
        raise ServiceError(422, "file_rejected", str(e))
    ud.previews[prev.batch_id] = dict(preview=prev, sha=sha, done=False)
    return clean(dict(batch_id=prev.batch_id, doc_type=dt, doc_type_ambiguous=det["ambiguous"] and not doc_type, detection=det, mapping=mp, columns=list(df.columns),
                      summary=prev.summary, accepted_sample=prev.accepted[:20], rejected=prev.rejected[:100], duplicates=prev.duplicates[:50], warnings=prev.warnings,
                      requires_confirmation=True, notice="Nothing is saved until you confirm. Uploaded files never trigger payments."))


def upload_confirm(state: AppState, user, batch_id: str, confirmed: bool, include_repeated_in_file: bool = False) -> dict:
    ud = state.get(user)
    rec = ud.previews.get(batch_id)
    if rec is None:
        raise ServiceError(404, "not_found", "Import not found.")          # also what another user's batch id returns
    if confirmed is not True:
        raise ServiceError(422, "confirmation_required", "Confirm the import to save these rows.")
    with state.lock:
        if rec["done"]:
            raise ServiceError(409, "already_confirmed", "This import was already saved.")
        prev = rec["preview"]
        rows = list(prev.accepted)
        if include_repeated_in_file:
            rows += [d for d in prev.duplicates if d["reason"] == "repeated in this file" and d["kind"] == "possible"]
        if not rows:
            raise ServiceError(422, "nothing_to_import", "There are no valid rows to import.")
        t = prev.doc_type
        target = dict(sales=ud.sales, settlements=ud.settlements, expenses=ud.expenses, personal_expenses=ud.expenses, earnings=ud.earnings, payouts=ud.payouts)[t]
        clf = state.classifier(user.user_id)
        for r in rows:
            r = dict(r); r["batch_id"] = batch_id
            if t in ("expenses", "personal_expenses") and not r.get("category"):
                pr = clf.predict(r.get("description") or r.get("payee") or "")
                r.update(category=pr["category"], category_source="model", category_confidence=pr["confidence"])
            target.append(r); ud.keys.add(r["row_key"])
        rec["done"] = True; ud.file_hashes.add((rec["sha"], t))
        entry = dict(batch_id=batch_id, doc_type=t, file_name=prev.file_name, rows_imported=len(rows), rows_rejected=len(prev.rejected), rows_duplicate=len(prev.duplicates),
                     confirmed_at=datetime.now(timezone.utc).isoformat())
        ud.imports.append(entry)
        state.wallet._log(user.user_id, "import_confirmed", batch_id=batch_id, doc_type=t, rows=len(rows))
    return clean(dict(ok=True, **entry))


def upload_history(state, user) -> list:
    return clean(sorted(state.get(user).imports, key=lambda e: e["confirmed_at"], reverse=True))


# ------------------------------------------------------------------ merchant
def merchant_summary(state, user, period: str = "this month") -> dict:
    _need(user, "merchant"); ud = state.get(user)
    per = A.resolve_period(period, today())
    if per is None:
        raise ServiceError(422, "invalid_period", "Use: today, this week, last week, this month, last month.")
    m = A.merchant_period(ud.sales, ud.expenses, per["start"], per["end"])
    return clean(dict(period_label=per["label"], source="your uploaded/imported records", has_data=bool(ud.sales), **m))


def merchant_transactions(state, user, page: int = 1, page_size: int = 25) -> dict:
    _need(user, "merchant"); ud = state.get(user)
    page, page_size = max(1, page), min(100, max(1, page_size))
    rows = sorted(ud.sales, key=lambda r: (r["date"], r["txn_id"]), reverse=True)
    return clean(dict(page=page, page_size=page_size, total=len(rows), items=rows[(page - 1) * page_size: page * page_size]))


def merchant_reconciliation(state, user) -> dict:
    _need(user, "merchant"); ud = state.get(user)
    if not ud.sales or not ud.settlements:
        return dict(status="needs_files", message="Upload a sales file and a settlement statement to reconcile.", items=[])
    return clean(dict(status="ok", **run_reconcile(ud.sales, ud.settlements, today())))


def merchant_forecast(state, user, horizon: int = 14) -> dict:
    _need(user, "merchant"); ud = state.get(user)
    rows = [(s["date"], float(s["amount"])) for s in ud.sales if s.get("status") in ("success", None)]
    if not rows:
        return dict(status="no_data", message="Upload sales to see a forecast.")
    series = F.prepare_daily(rows)
    res = F.forecast_sales(series, min(30, max(1, horizon)))
    res["history"] = [dict(date=d.date().isoformat(), value=round(float(v), 2)) for d, v in series.iloc[-28:].items()]
    return clean(res)


def _fee_rate(ud) -> float:
    g = sum(float(s["gross_amount"]) for s in ud.settlements if s.get("gross_amount") is not None and s.get("fee") is not None)
    f = sum(float(s["fee"]) for s in ud.settlements if s.get("gross_amount") is not None and s.get("fee") is not None)
    return f / g if g else 0.0


def merchant_cashflow(state, user, days: int = 14) -> dict:
    _need(user, "merchant"); ud = state.get(user)
    fc = merchant_forecast(state, user, days)
    if fc.get("status") == "no_data":
        return fc
    rate, lag = _fee_rate(ud), 1
    start = today()
    inflows: dict[str, float] = {}
    for x in fc["forecast"]:
        d = (date.fromisoformat(x["date"]) + timedelta(days=lag)).isoformat()
        inflows[d] = inflows.get(d, 0.0) + x["value"] * (1 - rate)
    bal = float(state.wallet.store.balance(user.user_id, "main"))
    pays = [p for p in ud.payables if p.get("status", "pending") == "pending"]
    buf = ud.buffer or C.buffer_for(float(np.mean([h["value"] for h in fc["history"]])))
    proj = C.project(bal, inflows, pays, buf, start, days)
    plan = C.plan_payouts(bal, inflows, pays, buf, start, days)
    for p in plan:
        p["can_pay_now_from_wallet"] = bal >= p["amount"]
    return clean(dict(status="ok", wallet_balance=bal, buffer=buf, expected_inflows=dict(method="sales forecast × (1 − observed fee rate), received 1 day later", fee_rate=round(rate, 4),
                      forecast_model=fc["model"]), projection=proj["rows"], alert=proj["alert"], payout_plan=plan, lowest=proj["lowest"],
                      assumptions=["Inflows are forecasts, not promises.", "Payables are paid on due dates unless shifted within the grace window.", "Nothing is transferred automatically."]))


def merchant_anomalies(state, user) -> dict:
    _need(user, "merchant"); ud = state.get(user)
    df = pd.DataFrame([dict(date=e["date"], amount=float(e["amount"]), category=e.get("category") or "uncategorised") for e in ud.expenses])
    found = detect_unusual(df) if len(df) else []
    for f in found:
        f["review_status"] = ud.anomaly_review.get(f["index"], "pending")
    return clean(dict(items=found, records_checked=len(df)))


def review_anomaly(state, user, index: int, review_status: str) -> dict:
    _need(user, "merchant")
    if review_status not in ("pending", "reviewed", "dismissed", "resolved"):
        raise ServiceError(422, "invalid_status", "Invalid review status.")
    state.get(user).anomaly_review[index] = review_status
    return dict(ok=True)


def classify(state, user, text: str, correct_to: str | None = None) -> dict:
    clf = state.classifier(user.user_id)
    if correct_to:
        try:
            clf.add_feedback(text, correct_to, user.user_id)
        except ValueError as e:
            raise ServiceError(422, "invalid_feedback", str(e))
    return clean(dict(clf.predict(text), feedback_recorded=bool(correct_to)))


# ------------------------------------------------------------------ gig worker
def _gig_data(ud):
    return dict(earnings=ud.earnings, profile=ud.profile, expenses=ud.expenses)


def gig_summary(state, user) -> dict:
    _need(user, "gig"); ud = state.get(user)
    if not ud.earnings:
        return dict(status="needs_files", message="Upload your earnings statement to see weekly income.")
    t = today(); mon = t - timedelta(days=t.weekday())
    this_w, last_w = A.gig_period(ud.earnings, mon, t), A.gig_period(ud.earnings, mon - timedelta(days=7), mon - timedelta(days=1))
    weekly = A.weekly_net(ud.earnings, t)
    exp30 = A.merchant_period([], ud.expenses, t - timedelta(days=29), t)
    return clean(dict(status="ok", this_week=this_w, last_week=last_w, weekly_net_history=weekly, stats=S.income_stats(weekly), forecast=F.forecast_weekly_income(weekly),
                      personal_expenses_30d=dict(total=exp30["expenses"], by_category=exp30["expense_categories"]), source="your uploaded earnings and expenses"))


def gig_plan(state, user) -> dict:
    _need(user, "gig"); ud = state.get(user)
    if not ud.profile.get("essentials") and ud.profile.get("essentials") != 0:
        raise ServiceError(422, "needs_onboarding", "Finish onboarding to get a savings plan.")
    try:
        pl = S.plan_goal(**plan_kwargs(_gig_data(ud), today()))
    except ValueError as e:
        raise ServiceError(422, "cannot_plan", str(e))
    g = ud.profile.get("goal") or {}
    return clean(dict(plan=pl, goal=dict(g, progress_pct=round(100 * g.get("saved", 0) / g["target"], 1) if g.get("target") else None)))


def gig_scenario(state, user, pct: float) -> dict:
    _need(user, "gig"); ud = state.get(user)
    try:
        kw = plan_kwargs(_gig_data(ud), today()); res = S.income_drop_scenario(pct, **kw)
    except ValueError as e:
        raise ServiceError(422, "invalid_scenario", str(e))
    return clean(res)


# ------------------------------------------------------------------ recommendations, assistant
def recommendations(state, user, refresh: bool = True) -> list:
    ud = state.get(user)
    if refresh and user.role in ("merchant", "gig"):
        fresh = []
        if user.role == "merchant":
            if ud.sales and ud.settlements:
                fresh += R.from_reconciliation(run_reconcile(ud.sales, ud.settlements, today()))
            cf = merchant_cashflow(state, user)
            if cf.get("status") == "ok":
                fresh += R.from_cashflow(cf["alert"], cf["payout_plan"])
            fresh += R.from_anomalies(merchant_anomalies(state, user)["items"])
        else:
            pl = gig_plan(state, user)
            fresh += R.from_savings(pl["plan"], (ud.profile.get("goal") or {}).get("name", "your goal"))
        have = {(r["type"], r["title"]) for r in ud.recommendations}
        ud.recommendations += [clean(r) for r in fresh if (r["type"], r["title"]) not in have]
    return ud.recommendations


def set_recommendation_status(state, user, rec_id: str, status: str) -> dict:
    if status not in R.STATUSES:
        raise ServiceError(422, "invalid_status", "Invalid status.")
    for r in state.get(user).recommendations:
        if r["recommendation_id"] == rec_id:
            r["status"] = status; return r
    raise ServiceError(404, "not_found", "Recommendation not found.")


def ask(state, user, question: str) -> dict:
    if user.role not in ("merchant", "gig"):
        raise ServiceError(403, "forbidden", "The assistant is for merchant and gig-worker accounts.")
    q = (question or "").strip()
    if not 3 <= len(q) <= 300:
        raise ServiceError(422, "invalid_question", "Ask a question between 3 and 300 characters.")
    ud = state.get(user)
    data = dict(sales=ud.sales, expenses=ud.expenses, earnings=ud.earnings, profile=ud.profile)
    if user.role == "merchant" and ud.sales and ud.settlements:
        data["recon"] = run_reconcile(ud.sales, ud.settlements, today())
    llm = provider_from_env()
    try:
        out = Assistant(data, llm).answer(q, user.role, today())
    except (KeyError, ValueError) as e:
        out = dict(answer="I need a bit more information first (for example, finish onboarding or upload your records).", needs_clarification=True, period=None, calculation=[], assumptions=[], source="deterministic")
    out.pop("data", None)
    state.conversations.append(dict(user_id=user.user_id, question=sanitize_text(q), intent=out.get("intent"), answer=out["answer"], llm_provider=llm.name, source=out.get("source"),
                                    created_at=datetime.now(timezone.utc).isoformat()))
    return clean(dict(out, llm_provider=llm.name))


# ------------------------------------------------------------------ wallet (SIMULATED)
def wallet_view(state, user) -> dict:
    if user.role not in ("merchant", "gig"):
        raise ServiceError(403, "forbidden", "Wallet demo is for merchant and gig-worker accounts.")
    w = state.wallet
    return clean(dict(label="SIMULATED demo wallet. No real money moves.", adapter=w.adapter.name, balances=w.store.balances(user.user_id), history=w.history(user.user_id),
                      audit=[a for a in w.store.audit if a["user_id"] == user.user_id][-20:]))


def wallet_propose(state, user, body: dict) -> dict:
    ud = state.get(user); kind = body.get("kind")
    allowed = {"merchant": "merchant_payout", "gig": "savings_allocation"}.get(user.role)
    if kind != allowed:
        raise ServiceError(403, "forbidden", "This action is not available for your account type.")
    amount, purpose, dest, meta = body.get("amount"), body.get("purpose") or "", body.get("destination"), {}
    if kind == "merchant_payout":
        pid = body.get("payable_id")
        pay = next((p for p in ud.payables if p.get("payable_id") == pid and p.get("status", "pending") == "pending"), None)
        if pay is None:
            raise ServiceError(404, "payable_not_found", "Choose one of your pending payments.")
        amount, dest, purpose, meta = pay["amount"], pay["payee"], f"Pay {pay['payee']} (demo)", dict(payable_id=pid)   # amount comes from the server record, not the client
    else:
        try:
            cap = gig_plan(state, user)["plan"]["capacity_monthly"]
            if Decimal(str(amount)) > Decimal(str(cap)):
                raise ServiceError(422, "above_safe_capacity", f"₹{cap:,.0f} a month is the most we can recommend after essentials and your emergency reserve.")
        except (ArithmeticError, ValueError):
            raise ServiceError(422, "invalid_amount", "Enter a valid amount.")
        purpose = purpose or f"Save for {(ud.profile.get('goal') or {}).get('name', 'goal')} (simulated)"
        meta = dict(goal=True)
    try:
        p = state.wallet.propose(user.user_id, kind, amount, purpose, dest)
    except WalletError as e:
        raise ServiceError(422, "invalid_action", str(e))
    state.proposal_meta[p["proposal_id"]] = dict(meta, user_id=user.user_id, applied=False)
    return clean(p)


def wallet_confirm(state, user, proposal_id: str, idempotency_key: str, confirmed: bool) -> dict:
    ud = state.get(user)
    meta = state.proposal_meta.get(proposal_id)
    if meta is None or meta["user_id"] != user.user_id:
        raise ServiceError(404, "not_found", "Proposal not found.")
    try:
        res = state.wallet.confirm(user.user_id, proposal_id, idempotency_key, confirmed)
    except ConflictError as e:
        raise ServiceError(409, "idempotency_conflict", str(e))
    except WalletError as e:
        raise ServiceError(422, "cannot_confirm", str(e))
    with state.lock:
        if res["status"] == "success" and not meta["applied"]:
            meta["applied"] = True
            if meta.get("payable_id") is not None:
                for p in ud.payables:
                    if p["payable_id"] == meta["payable_id"]:
                        p["status"] = "paid_simulated"
            if meta.get("goal") and ud.profile.get("goal"):
                ud.profile["goal"]["saved"] = float(ud.profile["goal"].get("saved", 0)) + float(res["amount"])
    return clean(res)


# ------------------------------------------------------------------ partner (aggregates only)
def partner_metrics(state, user) -> dict:
    _need(user, "partner")
    users = [u for u in state.users.values() if u.role in ("merchant", "gig")]
    acts = [a for a in state.wallet.store.actions.values() if a["status"] == "success"]
    live = dict(merchants=sum(u.role == "merchant" for u in users), gig_workers=sum(u.role == "gig" for u in users), confirmed_uploads=sum(len(u.imports) for u in users),
                recommendations=sum(len(u.recommendations) for u in users), assistant_questions=len(state.conversations), simulated_wallet_actions=len(acts),
                simulated_wallet_volume_inr=float(sum(a["amount"] for a in acts)))
    return clean(dict(label="Aggregate demo metrics. No individual records are exposed.", live_demo_environment=live, synthetic_cohort=synth.partner_cohort(),
                      notes=["'live_demo_environment' counts activity in this running prototype only.", "'synthetic_cohort' is generated demo data, not Paytm data."]))


# ------------------------------------------------------------------ demo helpers and journey
def load_sample(state: AppState, user) -> dict:
    """Demo accounts only: fill an empty workspace with SYNTHETIC sample data so the whole journey can be tried quickly."""
    if not getattr(user, "is_demo", False):
        raise ServiceError(403, "demo_only", "Sample data is only available for demo accounts.")
    ud = state.get(user)
    if getattr(ud, "sample_loaded", False):
        raise ServiceError(409, "already_loaded", "Sample data is already loaded.")
    with state.lock:
        if user.role == "merchant":
            m = synth.meena()
            ud.sales, ud.settlements, ud.expenses, ud.payables = list(m["sales"]), list(m["settlements"]), list(m["expenses"]), [dict(p) for p in m["payables"]]
            ud.buffer = ud.buffer or m["buffer"]
            for r in ud.sales + ud.settlements + ud.expenses:
                r.setdefault("row_key", f"sample:{id(r)}")
            main = m["wallet_main"]
        elif user.role == "gig":
            g = synth.imran()
            ud.earnings, ud.expenses = list(g["earnings"]), list(g["personal_expenses"])
            prof = dict(g["profile"]); prof.update({k: v for k, v in ud.profile.items() if v not in (None, {}, "")})
            if not (ud.profile.get("goal") or {}).get("target"):
                prof["goal"] = g["profile"]["goal"]
            ud.profile = prof
            main = g["wallet_main"]
        else:
            raise ServiceError(403, "forbidden", "Not available for this account type.")
        if state.wallet.store.balance(user.user_id, "main") == 0:
            state.wallet.seed_balance(user.user_id, "main", main)
        ud.sample_loaded = True
        state.wallet._log(user.user_id, "sample_data_loaded", role=user.role)
    return dict(ok=True, message="Synthetic sample data loaded. It is clearly demo data, not real records.")


def journey(state: AppState, user) -> dict:
    """Where the user is on the path: profile -> data -> insights -> wallet. Drives the 'next step' prompts."""
    if user.role not in ("merchant", "gig"):
        raise ServiceError(403, "forbidden", "Not available for this account type.")
    ud = state.get(user)
    has_data = bool(ud.sales) if user.role == "merchant" else bool(ud.earnings)
    recs = ud.recommendations
    wallet_done = any(a["user_id"] == user.user_id and a["status"] == "success" for a in state.wallet.store.actions.values())
    steps = [
        dict(key="profile", label="Tell us about you", done=ud.onboarded, to="/onboarding"),
        dict(key="data", label="Add your records" if user.role == "merchant" else "Add your earnings", done=has_data, to="/app/upload"),
        dict(key="insights", label="Review insights", done=any(r["status"] != "new" for r in recs), to="/app/insights"),
        dict(key="wallet", label="Try a simulated wallet step", done=wallet_done, to="/app/wallet"),
    ]
    nxt = next((s for s in steps if not s["done"]), None)
    return clean(dict(steps=steps, next=nxt, sample_available=bool(getattr(user, "is_demo", False)) and not getattr(ud, "sample_loaded", False) and not has_data))
