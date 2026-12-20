# Paytm FlowPilot (hackathon prototype)

AI-assisted financial intelligence for merchants and gig workers, built for **Paytm AI Hackathon, Theme 2: Wallet**.
Three experiences on one platform: **FlowPilot** (cash flow and payout planning), **MerchantBrain** (sales, expenses, settlements) and **GigSaathi** (variable income and savings goals).

> **Honest status.** All data is **synthetic**. The wallet is a **simulated ledger**: no real payment is made and no live Paytm API is called. A mock adapter marks the future integration boundary.

## What is built and verified

| Area | Status |
|---|---|
| Ingestion: CSV, XLSX, text PDF (scanned PDFs say OCR is not configured), validation, doc-type detection, column mapping, rejected rows, duplicates, formula-injection guard, templates | Built, **58 offline tests pass** |
| Reconciliation: transaction-ID and date-window matching, evidence, exact/probable/short/missing/duplicate | Built, tested (incl. the ₹50,000 / ₹49,500 / ₹47,500 example) |
| Forecasting: weekday baseline, ridge regression, optional XGBoost, holdout WAPE vs baseline, limitations; gig weekly forecast | Built, tested |
| Anomalies (IsolationForest + reasons), duplicates, explainable TF-IDF classifier with feedback | Built, tested |
| Savings planner, income-drop what-if, adaptive contribution; cash-flow projection and payout planner | Built, tested |
| Simulated wallet: propose -> explicit confirm -> idempotency -> ledger -> audit; live adapter is a stub that refuses | Built, tested (incl. concurrent confirms) |
| Assistant: rule routing, deterministic answers, optional Gemini/Groq with number validation and fallback | Built, tested with fake providers |
| Service layer + FastAPI routes + Supabase schema and RLS | Service layer tested. **Routes and SQL are written but NOT yet executed** (see below) |
| Partner console API (aggregates only) | Built, tested for no identifiers |
| React frontend: landing, demo login, onboarding, upload wizard, Merchant (home, cash flow, settlements), Gig (home, goal plan, what-if), insights, assistant, wallet review/confirm, partner console | **Written; syntax-checked; not built or run** (no npm access here). Only the confirmation dialog was render-checked offline |
| Supabase-backed persistence | **Not wired yet.** The API keeps state in memory; `supabase/migrations` is the target schema |

**Not yet run anywhere:** the FastAPI app (`main.py`), the whole React app (`npm install`, `vite build` and the vitest suite have not been run), the SQL migrations, the Supabase JWT path, and the Gemini/Groq HTTP calls. They were written without network access to install FastAPI or Postgres. Run the steps below and report any error.

## Run the tests (no installs beyond pandas, numpy, scikit-learn, openpyxl, pdfplumber)

```bash
cd backend && python -m unittest discover -s tests -t .
```

## Run the API

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env        # DEMO_MODE=true works with no Supabase
uvicorn app.api.main:app --reload     # docs at http://localhost:8000/docs
python -m app.seed                    # writes sample CSVs to ../sample_data
```

### API examples (demo tokens: `demo-meena`, `demo-imran`, `demo-partner`)

```bash
H="Authorization: Bearer demo-meena"
curl -H "$H" "localhost:8000/api/merchant/summary?period=this%20month"
curl -H "$H" localhost:8000/api/merchant/reconciliation
curl -H "$H" -F file=@sample_data/meena_sales.csv localhost:8000/api/uploads/preview      # nothing saved yet
curl -H "$H" -X POST localhost:8000/api/uploads/<batch_id>/confirm -H "Content-Type: application/json" -d '{"confirmed": true}'
curl -H "$H" -X POST localhost:8000/api/assistant -H "Content-Type: application/json" -d '{"question":"Which settlements are pending?"}'
curl -H "$H" -X POST localhost:8000/api/wallet/propose -H "Content-Type: application/json" -d '{"kind":"merchant_payout","payable_id":1}'
curl -H "$H" -X POST localhost:8000/api/wallet/confirm -H "Content-Type: application/json" -d '{"proposal_id":"<id>","idempotency_key":"my-key-0001","confirmed":true}'
curl -H "Authorization: Bearer demo-partner" localhost:8000/api/partner/metrics
curl -X POST localhost:8000/api/demo/register -H "Content-Type: application/json" -d '{"role":"merchant","name":"Ravi"}'   # returns a demo token
curl -H "Authorization: Bearer <that token>" -X POST localhost:8000/api/demo/load-sample                                  # synthetic data, demo accounts only
curl -H "Authorization: Bearer <that token>" localhost:8000/api/journey                                                      # next step
```
Errors always look like `{"error": {"code": "...", "message": "..."}}`.

## Demo scenarios (repeatable; the data is seeded)

1. **Meena (`demo-meena`)**: summary shows revenue and expenses. Reconciliation shows one settlement **₹2,000 short** (evidence lists sales, fee, expected and received), one missing settlement and one duplicate. Ask "Which settlements are pending?". Cash flow shows the wallet is below the buffer and the ₹18,000 supplier payment is not affordable today, so "pay" is blocked. Top up the demo wallet in code or tests to see a successful simulated payout.
2. **Imran (`demo-imran`)**: weekly earnings, plan (capacity after essentials and reserve), propose a ≤ capacity allocation, confirm with an idempotency key, goal progress increases once even if confirmed twice.
3. **Partner (`demo-partner`)**: aggregate counts and a labelled synthetic cohort; no user records.

## Run the frontend

```bash
cd frontend
npm install
npm run dev          # http://localhost:5173 (proxies /api to http://localhost:8000)
npm test             # vitest: formatting and the wallet confirmation dialog
```
### The end-to-end path in the UI

Landing -> **Get started** (ready demo account, or **Create a demo workspace** with just a name) -> onboarding -> **Upload files** (or load synthetic sample data) -> review the preview and confirm -> dashboard (Merchant: Home, Cash flow, Settlements; Gig: Home with goal plan and what-if) -> Insights and Ask, each linking to the page that explains it -> Wallet: review, tick the simulated-action box, confirm -> back to cash flow or goal progress. A progress bar on the main pages shows the next step. All pages refetch automatically after an import, sample load or wallet action.

Real sign-up with passwords needs Supabase Auth and is not wired. The login page also accepts a pasted Supabase access token. Demo accounts and sample data work only while `DEMO_MODE=true`.

The look follows the Paytm palette (deep navy `#002E6E`, cyan `#00BAF2`) in a custom layout. It does not copy Paytm's logo or screens. Layout is responsive: navy sidebar on desktop, a top bar and bottom tab bar with a "More" sheet on phones, tables scroll sideways, and tap targets are at least 44 px. This has **not** been checked in a real browser yet.

## Architecture

```mermaid
flowchart LR
  UI[React app] -->|Bearer token| API[FastAPI routes]
  API --> SVC[Service layer: authz + orchestration]
  SVC --> CORE[Core: ingest, reconcile, forecast, anomaly, classifier, savings, cashflow, wallet, assistant]
  SVC --> STATE[(In-memory state now / Supabase Postgres + RLS target)]
  CORE -. optional, sanitised aggregates only .-> LLM[Gemini / Groq adapter]
  CORE --> ADAPTER{{PaymentAdapter}}
  ADAPTER --> SIM[Simulated ledger]
  ADAPTER -. future, approved only .-> LIVE[Paytm live adapter: not implemented]
```

Key rules enforced in code: backend role checks on every route; LLM never computes totals and its output is discarded if it contains a number not in the facts; no payment from uploaded documents; wallet actions need explicit confirmation plus an idempotency key; amounts for payouts come from the server's record, not the client.

## Security and privacy notes

Uploads: extension, magic bytes, size cap (5 MB), row cap, formula-injection neutralising, PDF page cap, parser errors reported not hidden. LLM prompts pass through `sanitize_text` (masks long numbers, emails, UPI IDs) and receive only aggregates. RLS policies isolate users and business tenants; partners have no table access, only `partner_metrics()`. Consent records, retention and a rate limiter still need to be wired (table exists; no limiter yet).

## Known limitations

Day-first date convention for numeric dates. Scanned PDFs need OCR (not configured). Forecast accuracy is measured on one holdout window of synthetic data and says so. Classifier seed examples are small; corrections update it per user in memory only. Dev tokens (`demo-*`) must be disabled with `DEMO_MODE=false` in any shared deployment.

## Next phases

1. Run and fix the API, the frontend build and the SQL on a machine with network access. 2. Supabase repository for persistence and real auth (sign-up screen). 3. Visual and mobile pass in a real browser, plus Hindi labels. 4. RLS tests. 5. Consent UI, rate limiting, OCR option.
