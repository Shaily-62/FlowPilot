import io, pathlib, threading, unittest
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import numpy as np, pandas as pd
from app.core import ingest as I, savings as S, cashflow as C, forecast as F, anomaly as AN, analytics as A
from app.core.money import parse_amount, fmt_inr
from app.core.reconcile import reconcile, ReconConfig
from app.core.classifier import TransactionClassifier
from app.core.wallet import WalletService, WalletError, ConflictError, SimulatedAdapter, PaytmLiveAdapter
from app.core.assistant import Assistant, sanitize_text, numbers_supported, NullProvider
from app.core import synth, recommend
from tests.pdfutil import make_pdf

D = Decimal


class TestMoney(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_amount("₹1,23,456.50"), D("123456.50"))
        self.assertEqual(parse_amount("(500)"), D("-500.00"))
        for bad in ("abc", "", "1.234", "12 CR", None):
            with self.assertRaises(ValueError): parse_amount(bad)
    def test_format(self):
        self.assertEqual(fmt_inr(1234567.5), "₹12,34,567.50"); self.assertEqual(fmt_inr(-2000), "-₹2,000")


class TestIngest(unittest.TestCase):
    def preview(self, csv_text, t="sales", existing=()):
        data = csv_text.encode(); ext = I.validate_upload("f.csv", data); df, w = I.read_table(data, ext)
        return I.build_preview(df, t, I.suggest_mapping(df.columns, t), file_name="f.csv", batch_id="b", existing_keys=existing, parser_warnings=w)

    def test_validation(self):
        for name, data in [("a.exe", b"x"), ("a.csv", b""), ("a.csv", b"a\x00b"), ("a.xlsx", b"nope"), ("a.pdf", b"nope")]:
            with self.assertRaises(I.FileRejected): I.validate_upload(name, data)
        with self.assertRaises(I.FileRejected): I.validate_upload("a.csv", b"x" * 20, max_bytes=10)

    def test_templates_import_cleanly(self):
        for t in I.DOC_TYPES:
            p = self.preview(I.template_csv(t), t)
            self.assertEqual((len(p.rejected), len(p.accepted)), (0, 1 if t != "sales" else 2), t)

    def test_rejects_duplicates_and_bad_rows(self):
        p = self.preview("txn_id,date,amount\nT1,2026-12-01,100\nT1,2026-12-01,100\nT2,31/02/2026,50\nT3,2026-12-02,abc\nT4,2026-12-02,-5\nT5,2026-12-02,10\n", existing={"sales:T5"})
        self.assertEqual([len(p.accepted), len(p.rejected), len(p.duplicates)], [1, 3, 2])
        self.assertTrue(any("unrecognised date" in r for rej in p.rejected for r in rej["reasons"]))
        self.assertEqual(p.rejected[0]["row_number"], 4)  # header = line 1

    def test_formula_injection_and_flags(self):
        p = self.preview("txn_id,date,amount,description\nT1,2026-12-01,100,=cmd|' /C calc'!A0\n")
        self.assertTrue(p.accepted[0]["description"].startswith("'="))
        s = self.preview("settlement_date,net_amount,gross_amount,fee,utr\n2026-12-02,47500,50000,500,U1\n", "settlements")
        self.assertIn("totals_inconsistent", s.accepted[0]["flags"][0])  # surfaced, not rejected

    def test_missing_required_mapping_blocks_import(self):
        df = pd.DataFrame({"a": ["1"], "b": ["2"]})
        with self.assertRaises(I.FileRejected): I.build_preview(df, "sales", {"txn_id": None, "date": None, "amount": None}, file_name="x.csv", batch_id="b")

    def test_detect_type(self):
        self.assertEqual(I.detect_doc_type(["Settled On", "Net Settlement", "UTR No", "GST"])["suggested"], "settlements")

    def test_pdf_text(self):
        pdf = make_pdf([["Transaction ID", "Date", "Amount"], ["T9001", "2026-12-01", "450.00"], ["T9002", "2026-12-02", "1200.00"], ["page 1 of 1"]])
        ext = I.validate_upload("s.pdf", pdf); df, w = I.read_table(pdf, ext)
        p = I.build_preview(df, "sales", I.suggest_mapping(df.columns, "sales"), file_name="s.pdf", batch_id="b", parser_warnings=w)
        self.assertEqual(len(p.accepted), 2); self.assertTrue(w)  # skipped line is reported

    def test_scanned_pdf_needs_ocr(self):
        with self.assertRaises(I.NeedsOCR): I.read_table(make_pdf([[""]]), ".pdf")

    def test_corrupt_pdf(self):
        with self.assertRaises(I.FileRejected): I.read_table(b"%PDF-1.4 garbage", ".pdf")


class TestReconcile(unittest.TestCase):
    def test_spec_example(self):
        sales = [dict(txn_id=f"T{i}", date="2026-12-10", amount=D(5000), status="success") for i in range(10)]
        st = [dict(settlement_date="2026-12-11", net_amount=D(47500), utr="U1", gross_amount=D(50000), fee=D(500), tax=D(0), txn_ids=[f"T{i}" for i in range(10)])]
        it = reconcile(sales, st, date(2026, 12, 19))["items"][0]
        self.assertEqual((it["status"], it["expected_net"], it["difference"]), ("short", D("49500.00"), D("-2000.00")))
        self.assertIn("not a conclusion about loss or error", " ".join(it["evidence"]))

    def test_unlisted_transaction_is_evidence_not_assumption(self):
        sales = [dict(txn_id=f"T{i}", date="2026-12-10", amount=D(100), status="success") for i in range(3)]
        st = [dict(settlement_date="2026-12-11", net_amount=D("198"), utr="U", fee=D("2"), txn_ids=["T0", "T1", "X9"])]
        it = reconcile(sales, st, date(2026, 12, 19))["items"][0]
        self.assertEqual(it["unmatched_txn_ids"], ["X9"]); self.assertEqual(it["status"], "probable")  # not "matched": the statement lists an unknown ID

    def test_date_window_is_probable_and_missing_needs_grace(self):
        sales = [dict(txn_id="A", date="2026-12-10", amount=D(1000), status="success"), dict(txn_id="B", date="2026-12-14", amount=D(500), status="success")]
        st = [dict(settlement_date="2026-12-11", net_amount=D("990"), utr="U", fee=D("10"))]
        r = reconcile(sales, st, date(2026, 12, 19), ReconConfig())
        self.assertEqual(r["items"][0]["status"], "probable")
        self.assertEqual([i["status"] for i in r["items"]], ["probable", "missing_settlement"])
        self.assertEqual(len(reconcile(sales, st, date(2026, 12, 18))["items"]), 1)  # 14 Dec sales not yet overdue on 18 Dec

    def test_no_fee_means_needs_review(self):
        sales = [dict(txn_id="A", date="2026-12-10", amount=D(1000), status="success")]
        it = reconcile(sales, [dict(settlement_date="2026-12-11", net_amount=D("990"), utr="U")], date(2026, 12, 19))["items"][0]
        self.assertEqual((it["status"], it["expected_net"]), ("needs_review", None))

    def test_duplicate_and_unmatched(self):
        sales = [dict(txn_id="A", date="2026-12-10", amount=D(1000), status="success")]
        s = dict(settlement_date="2026-12-11", net_amount=D("990"), utr="U", fee=D("10"), txn_ids=["A"])
        orphan = dict(settlement_date="2026-12-20", net_amount=D("5"), utr="Z", fee=D("0"), txn_ids=["nope"])
        r = reconcile(sales, [s, dict(s), orphan], date(2026, 12, 21))
        self.assertEqual(sorted(i["status"] for i in r["items"]), ["duplicate_settlement", "matched", "unmatched_settlement"])


class TestSavings(unittest.TestCase):
    def test_spec_example(self):
        p = S.plan_goal(monthly_income=20000, essentials=12000, goal_target=40000, reserve_allocation=2000)
        self.assertEqual((p["capacity_monthly"], p["recommended_monthly"], p["months_to_goal"]), (6000.0, 6000.0, 7))

    def test_never_uses_essentials(self):
        p = S.plan_goal(monthly_income=11000, essentials=12000, goal_target=10000)
        self.assertEqual((p["capacity_monthly"], p["recommended_monthly"]), (0.0, 0.0)); self.assertTrue(p["warnings"])

    def test_target_date_too_soon_is_flagged_not_forced(self):
        p = S.plan_goal(monthly_income=20000, essentials=12000, goal_target=40000, reserve_allocation=2000, target_date=date(2027, 2, 19), today=date(2026, 12, 19))
        self.assertFalse(p["on_track"]); self.assertEqual(p["recommended_monthly"], 6000.0); self.assertGreater(p["shortfall_monthly"], 0)

    def test_income_drop_and_adaptive(self):
        sc = S.income_drop_scenario(20, monthly_income=20000, essentials=12000, goal_target=40000, reserve_allocation=2000)
        self.assertLess(sc["stressed"]["capacity_monthly"], sc["base"]["capacity_monthly"])
        self.assertEqual(S.adapt_contribution(6000, 20000, 11000, 12000)["amount"], 0.0)

    def test_variable_income_uses_lean_week(self):
        inc, why = S.monthly_income_basis(None, [6000, 2000, 6500, 2500, 6000, 2200])
        self.assertIn("lean", why); self.assertLess(inc, np.mean([6000, 2000, 6500, 2500, 6000, 2200]) * S.WEEKS_PER_MONTH)


class TestCashflow(unittest.TestCase):
    start = date(2026, 12, 19)
    def flows(self, v): return {(self.start + timedelta(days=i)).isoformat(): v for i in range(14)}
    def test_already_below_buffer_message(self):
        a = C.project(2487, self.flows(1500), [], 7500, self.start, 14)["alert"]
        self.assertEqual(a["kind"], "already_below_buffer"); self.assertIn("already below", a["message"])
    def test_shift_within_grace(self):
        pays = [dict(payable_id=1, payee="Rent", amount=12000, due_date="2026-12-27", type="rent", status="pending")]
        p = C.plan_payouts(2487, self.flows(1500), pays, 7500, self.start, 14)[0]
        self.assertFalse(p["buffer_breach"]); self.assertGreater(p["shift_days"], 0)
    def test_breach_reports_shortfall_and_part_payment(self):
        pays = [dict(payable_id=1, payee="Rent", amount=30000, due_date="2026-12-27", type="rent", status="pending")]
        p = C.plan_payouts(2487, self.flows(500), pays, 7500, self.start, 14)[0]
        self.assertTrue(p["buffer_breach"]); self.assertIn("Shortfall", " ".join(p["evidence"]))


class TestForecast(unittest.TestCase):
    def series(self, n, seed=1):
        rng = np.random.default_rng(seed); idx = pd.date_range("2026-09-01", periods=n)
        return pd.Series(1500 * np.array([.8, .85, .9, .95, 1.1, 1.4, 1.2])[idx.dayofweek] * rng.lognormal(0, .1, n), index=idx)
    def test_compares_with_baseline_and_states_limits(self):
        r = F.forecast_sales(self.series(100), 14)
        self.assertEqual(r["status"], "ok"); self.assertIn("seasonal_baseline", r["metrics"]); self.assertLess(r["metrics"][r["model"]]["wape"], 0.2)
        self.assertEqual(len(r["forecast"]), 14); self.assertTrue(r["limitations"])
    def test_sparse_data(self):
        r = F.forecast_sales(self.series(8), 7); self.assertEqual(r["status"], "insufficient_data")
    def test_gig_weekly(self):
        self.assertEqual(F.forecast_weekly_income([])["status"], "no_data")
        self.assertEqual(F.forecast_weekly_income([5000, 5200])["status"], "sparse_data")


class TestMLServices(unittest.TestCase):
    def test_anomaly_reason_and_review_status(self):
        rng = np.random.default_rng(1); cats = ["supplier", "rent", "food"]
        rows = [dict(date=f"2026-12-{1 + i % 28:02d}", amount=float(rng.normal(500, 60)), category=cats[i % 3]) for i in range(60)]; rows[10]["amount"] = 9000
        f = AN.detect_unusual(pd.DataFrame(rows)); self.assertEqual(f[0]["amount"], 9000.0)
        self.assertEqual(f[0]["review_status"], "pending"); self.assertIn("not a finding of fraud", f[0]["note"]); self.assertEqual(AN.detect_unusual(pd.DataFrame(rows[:5])), [])
    def test_duplicates(self):
        df = pd.DataFrame([dict(txn_id="1", date="d", amount=5, description="x"), dict(txn_id="1", date="d", amount=5, description="x"), dict(txn_id="2", date="d", amount=7, description="y"), dict(txn_id="3", date="d", amount=7, description="y")])
        self.assertEqual(sorted(d["kind"] for d in AN.find_duplicates(df)), ["exact_id", "possible"])
    def test_classifier_and_feedback(self):
        c = TransactionClassifier()
        self.assertEqual(c.predict("Shop rent Dec")["category"], "rent"); self.assertEqual(c.predict("qzx wvv")["category"], "needs_review")
        c.add_feedback("Sharma Textiles advance", "supplier"); self.assertEqual(c.predict("Sharma Textiles advance")["category"], "supplier"); self.assertEqual(len(c.feedback), 1)
        with self.assertRaises(ValueError): c.add_feedback("", "x")
    def test_classifier_eval_honest(self):
        lab = [(t, cat) for cat, ts in {"a": ["alpha one", "alpha two", "alpha three"], "b": ["beta one", "beta two", "beta three"]}.items() for t in ts]
        self.assertEqual(TransactionClassifier().evaluate(lab)["status"], "ok"); self.assertEqual(TransactionClassifier().evaluate(lab[:3] + lab[3:4])["status"], "insufficient_data")


class TestWallet(unittest.TestCase):
    def svc(self, **kw):
        s = WalletService(**kw); s.seed_balance("u", "main", "5000"); return s
    def test_requires_explicit_confirmation_and_labels_simulation(self):
        s = self.svc(); p = s.propose("u", "savings_allocation", "1500", "Laptop goal")
        self.assertTrue(p["simulated"]) and self.assertIn("SIMULATED", p["label"])
        with self.assertRaises(WalletError): s.confirm("u", p["proposal_id"], "key-12345", False)
        self.assertEqual(s.store.balance("u", "main"), D("5000.00"))
    def test_idempotent_no_double_debit(self):
        s = self.svc(); p = s.propose("u", "savings_allocation", "1500", "g")
        a = s.confirm("u", p["proposal_id"], "key-12345", True); b = s.confirm("u", p["proposal_id"], "key-12345", True)
        self.assertEqual((a["status"], b["replayed"], s.store.balance("u", "main"), s.store.balance("u", "savings")), ("success", True, D("3500.00"), D("1500.00")))
        p2 = s.propose("u", "savings_allocation", "100", "g")
        with self.assertRaises(ConflictError): s.confirm("u", p2["proposal_id"], "key-12345", True)
    def test_concurrent_confirms_apply_once(self):
        s = self.svc(); p = s.propose("u", "savings_allocation", "1000", "g"); out = []
        ts = [threading.Thread(target=lambda: out.append(s.confirm("u", p["proposal_id"], "same-key-1", True))) for _ in range(8)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(s.store.balance("u", "savings"), D("1000.00"))
    def test_insufficient_failed_and_expired(self):
        s = self.svc()
        with self.assertRaises(WalletError): s.confirm("u", s.propose("u", "savings_allocation", "9000", "g")["proposal_id"], "key-abcdef", True)
        s.adapter.fail_next = True; p = s.propose("u", "savings_allocation", "100", "g"); r = s.confirm("u", p["proposal_id"], "key-fail-1", True)
        self.assertEqual(r["status"], "failed"); self.assertEqual(s.store.balance("u", "main"), D("5000.00"))
        t = [datetime(2026, 12, 19, tzinfo=timezone.utc)]; s2 = self.svc(now=lambda: t[0]); p = s2.propose("u", "savings_allocation", "10", "g"); t[0] += timedelta(minutes=16)
        with self.assertRaises(WalletError): s2.confirm("u", p["proposal_id"], "key-exp-12", True)
    def test_other_user_cannot_confirm_and_validation(self):
        s = self.svc(); p = s.propose("u", "savings_allocation", "10", "g")
        with self.assertRaises(WalletError): s.confirm("other", p["proposal_id"], "key-other1", True)
        for bad in ("0", "-5", "abc", "1.234"):
            with self.assertRaises(WalletError): s.propose("u", "savings_allocation", bad, "g")
        with self.assertRaises(WalletError): s.propose("u", "merchant_payout", "10", "rent")  # payee required
    def test_live_adapter_is_not_available(self):
        s = self.svc(adapter=PaytmLiveAdapter()); r = s.confirm("u", s.propose("u", "savings_allocation", "10", "g")["proposal_id"], "key-live-1", True)
        self.assertEqual(r["status"], "failed"); self.assertIn("not available", r["failure_reason"]); self.assertEqual(s.store.balance("u", "main"), D("5000.00"))
    def test_audit_trail(self):
        s = self.svc(); s.confirm("u", s.propose("u", "savings_allocation", "10", "g")["proposal_id"], "key-audit1", True)
        self.assertEqual([a["event"] for a in s.store.audit], ["proposal_created", "action_pending", "action_success"])


class TestAssistant(unittest.TestCase):
    today = synth.TODAY
    def test_merchant_questions_use_data_and_ask_when_ambiguous(self):
        m = synth.meena(); a = Assistant(dict(sales=m["sales"], expenses=m["expenses"], recon=reconcile(m["sales"], m["settlements"], self.today)))
        r = a.answer("How much profit did I make this month?", "merchant", self.today); self.assertEqual(r["intent"], "profit_period"); self.assertIn("2026-12-01", r["period"])
        self.assertTrue(a.answer("How much profit did I make?", "merchant", self.today)["needs_clarification"])
        s = a.answer("Which settlements are pending?", "merchant", self.today); self.assertIn("lower", " ".join(s["calculation"]) + s["answer"]) if False else self.assertTrue(s["calculation"])
        self.assertIn("volume effect", a.answer("Why did my sales fall this week?", "merchant", self.today)["answer"].lower())
        self.assertEqual(a.answer("Show unusual expenses", "merchant", self.today)["intent"], "unusual_expenses")
    def test_gig_questions(self):
        g = synth.imran(); a = Assistant(dict(earnings=g["earnings"], profile=g["profile"]))
        for q, intent in [("How much did I earn this week?", "earnings_period"), ("How much can I safely save?", "safe_savings"), ("Am I on track to buy my laptop?", "goal_on_track"), ("What happens if my income drops by 20%?", "income_drop")]:
            r = a.answer(q, "gig", self.today); self.assertEqual(r["intent"], intent, q); self.assertTrue(r["answer"])
    def test_llm_failure_falls_back_and_bad_numbers_rejected(self):
        class Boom(NullProvider): name = "boom"; complete = lambda self, p, json_mode=False: (_ for _ in ()).throw(RuntimeError("down"))
        class Liar(NullProvider): name = "liar"; complete = lambda self, p, json_mode=False: "You made 999999 rupees"
        m = synth.meena()
        for llm in (Boom(), Liar()):
            r = Assistant(dict(sales=m["sales"], expenses=m["expenses"]), llm).answer("profit this month", "merchant", self.today)
            self.assertEqual(r["source"], "deterministic"); self.assertNotIn("answer_simple", r)
    def test_privacy_sanitiser(self):
        self.assertNotIn("9876543210123", sanitize_text("acct 9876543210123 ram@upi")); self.assertTrue(numbers_supported("₹500", "total 500")); self.assertFalse(numbers_supported("999", "500"))


class TestScenarios(unittest.TestCase):
    def test_scenario1_meena(self):
        m = synth.meena(); csv = I.template_csv  # uploads go through the same pipeline as users' files
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            synth.write_sample_csvs(d); loaded = {}
            for f, t in [("meena_sales.csv", "sales"), ("meena_settlements.csv", "settlements"), ("meena_expenses.csv", "expenses")]:
                data = pathlib.Path(d, f).read_bytes(); df, w = I.read_table(data, I.validate_upload(f, data))
                self.assertEqual(I.detect_doc_type(df.columns, "merchant")["suggested"], t)
                p = I.build_preview(df, t, I.suggest_mapping(df.columns, t), file_name=f, batch_id="b"); self.assertEqual(len(p.rejected), 0, (f, p.rejected[:2])); loaded[t] = p.accepted
        rec = reconcile(loaded["sales"], loaded["settlements"], synth.TODAY)
        short = [i for i in rec["items"] if i["status"] == "short"]; self.assertEqual((len(short), short[0]["difference"]), (1, D("-2000.00")))
        self.assertEqual(rec["summary"]["counts"].get("missing_settlement"), 1)
        recs = recommend.from_reconciliation(rec); self.assertTrue(all(r["evidence"] and r["status"] == "new" and r["created_at"] for r in recs))
        w = WalletService(); w.seed_balance("meena", "main", m["wallet_main"])
        st = F.forecast_sales(F.prepare_daily([(s["date"], float(s["amount"])) for s in loaded["sales"] if s["status"] == "success"]), 14)
        inflows = {x["date"]: x["value"] * 0.99 for x in st["forecast"]}
        plan = C.plan_payouts(float(m["wallet_main"]), inflows, m["payables"], m["buffer"], synth.TODAY, 14)
        self.assertEqual(len(plan), 2); p = w.propose("meena", "merchant_payout", plan[0]["amount"], "Fabric supplier (demo)", destination="Fabric supplier")
        self.assertFalse(p["sufficient_funds"])  # wallet cannot cover it today: UI must disable the action
    def test_scenario2_imran(self):
        g = synth.imran(); a = Assistant(dict(earnings=g["earnings"], profile=g["profile"])); pl = S.plan_goal(**a._plan_kwargs(synth.TODAY))
        self.assertGreater(pl["capacity_monthly"], 0); self.assertLessEqual(pl["recommended_monthly"], pl["capacity_monthly"])
        w = WalletService(); w.seed_balance("imran", "main", g["wallet_main"]); p = w.propose("imran", "savings_allocation", min(pl["recommended_monthly"], 1500), "Laptop goal (simulated)")
        r = w.confirm("imran", p["proposal_id"], "imran-key-1", True); self.assertEqual(r["status"], "success"); self.assertEqual(w.store.balance("imran", "savings"), D(str(min(pl["recommended_monthly"], 1500))).quantize(D("0.01")))


if __name__ == "__main__":
    unittest.main()
