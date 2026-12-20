"""FastAPI app. Routes are thin: authenticate -> call a tested service function -> return JSON.
Run: uvicorn app.api.main:app --reload   |   Docs: /docs (OpenAPI)"""
from __future__ import annotations
import json, os
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from pydantic import BaseModel, Field
from ..core import ingest as I, synth
from . import demo_accounts
from . import service as V
from .security import DEMO_USERS, User, current_user, demo_mode, require
from .state import AppState

app = FastAPI(title="Paytm FlowPilot API", version="0.1.0",
              description="Prototype. Synthetic demo data. The wallet is a SIMULATED ledger: no real payments, no live Paytm APIs.")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",")],
                   allow_methods=["GET", "POST", "PATCH"], allow_headers=["Authorization", "Content-Type"])
state = AppState()
MAX_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", I.MAX_BYTES))


# ---- consistent errors: {"error": {"code", "message"}}
def _err(status: int, code: str, message: str):
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})

@app.exception_handler(V.ServiceError)
async def _svc(_, e: V.ServiceError): return _err(e.status, e.code, e.message)

@app.exception_handler(HTTPException)
async def _http(_, e: HTTPException): return _err(e.status_code, "http_error", str(e.detail))

@app.exception_handler(RequestValidationError)
async def _val(_, e: RequestValidationError): return _err(422, "validation_error", "; ".join(f"{'.'.join(map(str, x['loc'][1:]))}: {x['msg']}" for x in e.errors()))

@app.middleware("http")
async def _headers(request: Request, call_next):
    r = await call_next(request)
    r.headers.update({"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})
    return r


# ---- models
class OnboardMerchant(BaseModel):
    business_name: str = Field(min_length=1, max_length=120)
    category: str
    size: str | None = None
    approx_monthly_sales: float | None = Field(default=None, ge=0)
    safety_buffer: float | None = Field(default=None, ge=0)
    language: str = "en"

class Goal(BaseModel):
    name: str = Field(max_length=80)
    target: float = Field(gt=0)
    saved: float = Field(default=0, ge=0)
    target_date: str | None = None

class OnboardGig(BaseModel):
    name: str | None = None
    work_category: str = "other"
    platform: str | None = None
    monthly_income: float | None = Field(default=None, ge=0)
    essentials: float = Field(ge=0)
    existing_savings: float = Field(default=0, ge=0)
    reserve_months: float = Field(default=3, ge=0, le=12)
    goal: Goal | None = None
    language: str = "en"

class ConfirmImport(BaseModel):
    confirmed: bool
    include_repeated_in_file: bool = False

class Question(BaseModel):
    question: str = Field(min_length=3, max_length=300)

class Propose(BaseModel):
    kind: str
    amount: float | None = Field(default=None, gt=0)
    purpose: str | None = Field(default=None, max_length=200)
    destination: str | None = Field(default=None, max_length=80)
    payable_id: int | None = None

class ConfirmAction(BaseModel):
    proposal_id: str
    idempotency_key: str = Field(min_length=8, max_length=80)
    confirmed: bool

class Correction(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    correct_to: str | None = Field(default=None, max_length=40)

class Status(BaseModel):
    status: str


# ---- public
@app.get("/health", tags=["system"])
def health(): return dict(status="ok", demo_mode=demo_mode(), wallet="SIMULATED")

@app.get("/api/demo-accounts", tags=["auth"])
def list_demo_accounts():
    """Labelled demo logins. Send the token as 'Authorization: Bearer <token>'. Only when DEMO_MODE=true."""
    if not demo_mode(): raise HTTPException(404, "Demo mode is off.")
    return [dict(token=t, name=u.name, role=u.role, note="Synthetic demo account") for t, u in DEMO_USERS.items()]

class DemoRegister(BaseModel):
    role: str
    name: str = Field(min_length=2, max_length=60)


@app.post("/api/demo/register", tags=["auth"])
def demo_register(b: DemoRegister):
    """Demo sign-up (no password). Creates an EMPTY labelled demo workspace. Only when DEMO_MODE=true."""
    if not demo_mode(): raise HTTPException(404, "Demo mode is off.")
    try:
        token, u = demo_accounts.register(b.role, b.name)
    except ValueError as e:
        raise V.ServiceError(422, "invalid_registration", str(e))
    return dict(token=token, role=u.role, name=u.name, note="Demo account: synthetic data, simulated wallet.")


@app.post("/api/demo/load-sample", tags=["auth"])
def demo_load_sample(user: User = Depends(current_user)): return V.load_sample(state, user)


@app.get("/api/journey", tags=["auth"])
def journey(user: User = Depends(current_user)): return V.journey(state, user)


@app.get("/api/templates/{doc_type}.csv", tags=["uploads"], response_class=PlainTextResponse)
def template(doc_type: str):
    if doc_type not in I.DOC_TYPES: raise HTTPException(404, "Unknown document type.")
    return PlainTextResponse(I.template_csv(doc_type), media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{doc_type}_template.csv"'})

@app.get("/api/document-types", tags=["uploads"])
def document_types(user: User = Depends(current_user)):
    return [dict(doc_type=k, label=v["label"], required=v["required"], optional=v["optional"]) for k, v in I.DOC_TYPES.items() if v["persona"] in (user.role, "both")]


# ---- profile / onboarding
@app.get("/api/me", tags=["auth"])
def me(user: User = Depends(current_user)):
    ud = state.get(user); return dict(user_id=user.user_id, role=user.role, name=user.name, is_demo=user.is_demo, onboarded=ud.onboarded)

@app.post("/api/onboarding/merchant", tags=["onboarding"])
def onboard_merchant(b: OnboardMerchant, user: User = Depends(require("merchant"))): return V.onboard(state, user, b.model_dump())

@app.post("/api/onboarding/gig", tags=["onboarding"])
def onboard_gig(b: OnboardGig, user: User = Depends(require("gig"))): return V.onboard(state, user, b.model_dump())


# ---- uploads
@app.post("/api/uploads/preview", tags=["uploads"])
async def upload_preview(file: UploadFile = File(...), doc_type: str | None = Form(None), mapping: str | None = Form(None), user: User = Depends(current_user)):
    data = await file.read(MAX_BYTES + 1)           # never buffer more than the limit
    try:
        mp = json.loads(mapping) if mapping else None
    except json.JSONDecodeError:
        raise V.ServiceError(422, "invalid_mapping", "Column mapping must be valid JSON.")
    return V.upload_preview(state, user, file.filename or "upload", data, doc_type, mp)

@app.post("/api/uploads/{batch_id}/confirm", tags=["uploads"])
def upload_confirm(batch_id: str, b: ConfirmImport, user: User = Depends(current_user)): return V.upload_confirm(state, user, batch_id, b.confirmed, b.include_repeated_in_file)

@app.get("/api/uploads/history", tags=["uploads"])
def upload_history(user: User = Depends(current_user)): return V.upload_history(state, user)


# ---- merchant (MerchantBrain + FlowPilot)
M = Depends(require("merchant"))

@app.get("/api/merchant/summary", tags=["merchant"])
def m_summary(period: str = "this month", user: User = M): return V.merchant_summary(state, user, period)

@app.get("/api/merchant/transactions", tags=["merchant"])
def m_txns(page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=100), user: User = M): return V.merchant_transactions(state, user, page, page_size)

@app.get("/api/merchant/reconciliation", tags=["merchant"])
def m_recon(user: User = M): return V.merchant_reconciliation(state, user)

@app.get("/api/merchant/forecast", tags=["merchant"])
def m_forecast(horizon: int = Query(14, ge=1, le=30), user: User = M): return V.merchant_forecast(state, user, horizon)

@app.get("/api/merchant/cashflow", tags=["merchant"])
def m_cashflow(days: int = Query(14, ge=7, le=30), user: User = M): return V.merchant_cashflow(state, user, days)

@app.get("/api/merchant/anomalies", tags=["merchant"])
def m_anomalies(user: User = M): return V.merchant_anomalies(state, user)

@app.patch("/api/merchant/anomalies/{index}", tags=["merchant"])
def m_anomaly_review(index: int, b: Status, user: User = M): return V.review_anomaly(state, user, index, b.status)

@app.post("/api/classify", tags=["ml"])
def classify(b: Correction, user: User = Depends(current_user)): return V.classify(state, user, b.text, b.correct_to)


# ---- gig worker (GigSaathi)
G = Depends(require("gig"))

@app.get("/api/gig/summary", tags=["gig"])
def g_summary(user: User = G): return V.gig_summary(state, user)

@app.get("/api/gig/plan", tags=["gig"])
def g_plan(user: User = G): return V.gig_plan(state, user)

@app.get("/api/gig/scenario", tags=["gig"])
def g_scenario(income_drop_pct: float = Query(20, ge=0, le=100), user: User = G): return V.gig_scenario(state, user, income_drop_pct)


# ---- recommendations, assistant
@app.get("/api/recommendations", tags=["recommendations"])
def recs(user: User = Depends(current_user)): return V.recommendations(state, user)

@app.patch("/api/recommendations/{rec_id}", tags=["recommendations"])
def rec_status(rec_id: str, b: Status, user: User = Depends(current_user)): return V.set_recommendation_status(state, user, rec_id, b.status)

@app.post("/api/assistant", tags=["assistant"])
def assistant(b: Question, user: User = Depends(current_user)): return V.ask(state, user, b.question)


# ---- simulated wallet
@app.get("/api/wallet", tags=["wallet (simulated)"])
def wallet(user: User = Depends(current_user)): return V.wallet_view(state, user)

@app.post("/api/wallet/propose", tags=["wallet (simulated)"])
def wallet_propose(b: Propose, user: User = Depends(current_user)): return V.wallet_propose(state, user, b.model_dump())

@app.post("/api/wallet/confirm", tags=["wallet (simulated)"])
def wallet_confirm(b: ConfirmAction, user: User = Depends(current_user)): return V.wallet_confirm(state, user, b.proposal_id, b.idempotency_key, b.confirmed)


# ---- partner (aggregate only)
@app.get("/api/partner/metrics", tags=["partner"])
def partner(user: User = Depends(require("partner"))): return V.partner_metrics(state, user)
