"""Service-layer tests: upload -> preview -> confirm, isolation, wallet journeys, partner privacy. Runs without FastAPI."""
import json, tempfile, pathlib, unittest
from dataclasses import dataclass
from app.api import service as V
from app.api.state import AppState
from app.core import synth, ingest as I


@dataclass(frozen=True)
class U:
    user_id: str
    role: str
    name: str = "t"


MEENA, IMRAN, PARTNER = U("demo-meena", "merchant"), U("demo-imran", "gig"), U("demo-partner", "partner")


def err(fn, *a, **k):
    try:
        fn(*a, **k)
    except V.ServiceError as e:
        return e
    raise AssertionError("expected ServiceError")


class TestUploads(unittest.TestCase):
    def setUp(self):
        self.s = AppState(); self.dir = tempfile.mkdtemp(); synth.write_sample_csvs(self.dir)
        self.file = lambda n: pathlib.Path(self.dir, n).read_bytes()

    def test_full_import_flow_for_new_merchant(self):
        u = U("new-merchant", "merchant")
        V.onboard(self.s, u, dict(business_name="Test Tailors", category="tailoring", safety_buffer=5000))
        pv = V.upload_preview(self.s, u, "sales.csv", self.file("meena_sales.csv"))
        self.assertEqual((pv["doc_type"], pv["summary"]["rejected"]), ("sales", 0)); self.assertTrue(pv["requires_confirmation"])
        self.assertEqual(V.merchant_summary(self.s, u)["has_data"], False)                 # nothing saved before confirmation
        self.assertEqual(err(V.upload_confirm, self.s, u, pv["batch_id"], False).code, "confirmation_required")
        V.upload_confirm(self.s, u, pv["batch_id"], True)
        self.assertTrue(V.merchant_summary(self.s, u)["has_data"])
        self.assertEqual(err(V.upload_confirm, self.s, u, pv["batch_id"], True).code, "already_confirmed")
        self.assertEqual(err(V.upload_preview, self.s, u, "sales.csv", self.file("meena_sales.csv")).code, "file_already_imported")
        st = V.upload_preview(self.s, u, "settle.csv", self.file("meena_settlements.csv")); V.upload_confirm(self.s, u, st["batch_id"], True)
        r = V.merchant_reconciliation(self.s, u); self.assertEqual(r["status"], "ok"); self.assertTrue(any(i["status"] == "short" and i["difference"] == -2000 for i in r["items"]))
        self.assertEqual(len(V.upload_history(self.s, u)), 2)

    def test_duplicate_rows_across_files_are_not_reimported(self):
        u = U("m2", "merchant"); csv = "txn_id,date,amount\nT1,2026-12-01,100\nT2,2026-12-01,200\n".encode()
        a = V.upload_preview(self.s, u, "a.csv", csv); V.upload_confirm(self.s, u, a["batch_id"], True)
        b = V.upload_preview(self.s, u, "b.csv", csv + b"T3,2026-12-02,50\n")
        self.assertEqual((b["summary"]["accepted"], b["summary"]["duplicates"]), (1, 2))

    def test_rejections_and_wrong_persona(self):
        self.assertEqual(err(V.upload_preview, self.s, MEENA, "x.exe", b"abc").code, "file_rejected")
        self.assertEqual(err(V.upload_preview, self.s, MEENA, "e.csv", self.file("imran_earnings.csv"), "earnings").code, "wrong_document_type")
        self.assertEqual(err(V.upload_preview, self.s, PARTNER, "s.csv", self.file("meena_sales.csv")).status, 403)
        self.assertEqual(err(V.upload_preview, self.s, MEENA, "u.csv", b"foo,bar\n1,2\n").code, "choose_document_type")

    def test_other_users_cannot_confirm_my_batch(self):
        pv = V.upload_preview(self.s, U("a", "merchant"), "s.csv", self.file("meena_sales.csv"))
        self.assertEqual(err(V.upload_confirm, self.s, U("b", "merchant"), pv["batch_id"], True).status, 404)

    def test_expense_rows_are_classified_with_model_source(self):
        u = U("m3", "merchant"); csv = b"date,amount,description\n2026-12-01,12000,Shop rent December\n"
        pv = V.upload_preview(self.s, u, "e.csv", csv, "expenses"); V.upload_confirm(self.s, u, pv["batch_id"], True)
        row = self.s.get(u).expenses[0]; self.assertEqual((row["category"], row["category_source"]), ("rent", "model"))


class TestRoleIsolation(unittest.TestCase):
    def test_roles(self):
        s = AppState()
        for fn, u in [(V.merchant_summary, IMRAN), (V.merchant_reconciliation, PARTNER), (V.gig_plan, MEENA), (V.gig_summary, PARTNER), (V.partner_metrics, MEENA), (V.partner_metrics, IMRAN)]:
            self.assertEqual(err(fn, s, u).status, 403)
        self.assertEqual(err(V.wallet_view, s, PARTNER).status, 403)
        self.assertEqual(err(V.wallet_propose, s, MEENA, dict(kind="savings_allocation", amount=10)).status, 403)

    def test_users_see_only_their_data(self):
        s = AppState(); a = V.merchant_transactions(s, MEENA)["total"]; other = U("someone-else", "merchant")
        self.assertEqual(V.merchant_transactions(s, other)["total"], 0); self.assertGreater(a, 0)
        self.assertEqual(V.wallet_view(s, other)["balances"]["total"], 0)


class TestMeenaScenario(unittest.TestCase):
    def test_journey(self):
        s = AppState()
        sm = V.merchant_summary(s, MEENA, "last month"); self.assertIn("net_cash_flow", sm)
        rec = V.merchant_reconciliation(s, MEENA); self.assertEqual(rec["summary"]["counts"]["short"], 1)
        a = V.ask(s, MEENA, "Why is the received amount lower than expected? Which settlements are pending?")
        self.assertEqual(a["intent"], "pending_settlements"); self.assertIn("2,000", " ".join(a["calculation"]))
        cf = V.merchant_cashflow(s, MEENA); self.assertEqual(cf["status"], "ok"); self.assertTrue(cf["alert"])
        pay = cf["payout_plan"][0]; self.assertFalse(pay["can_pay_now_from_wallet"])
        p = V.wallet_propose(s, MEENA, dict(kind="merchant_payout", payable_id=1, amount=1))   # client amount ignored
        self.assertEqual(p["amount"], 18000); self.assertFalse(p["sufficient_funds"]); self.assertTrue(p["simulated"])
        self.assertEqual(err(V.wallet_confirm, s, MEENA, p["proposal_id"], "key-meena-1", True).code, "cannot_confirm")      # insufficient demo balance
        recs = V.recommendations(s, MEENA); self.assertTrue(recs and all(r["evidence"] for r in recs))
        self.assertEqual(len(V.recommendations(s, MEENA)), len(recs))                                                  # no duplicates on refresh

    def test_affordable_payout_succeeds_once_and_marks_payable(self):
        s = AppState(); s.wallet.seed_balance("demo-meena", "main", 20000)
        p = V.wallet_propose(s, MEENA, dict(kind="merchant_payout", payable_id=1))
        r1 = V.wallet_confirm(s, MEENA, p["proposal_id"], "key-meena-2", True); r2 = V.wallet_confirm(s, MEENA, p["proposal_id"], "key-meena-2", True)
        self.assertEqual((r1["status"], r2["replayed"]), ("success", True)); self.assertEqual(str(s.wallet.store.balance("demo-meena", "main")), "10200.00")
        self.assertEqual(next(x for x in s.users["demo-meena"].payables if x["payable_id"] == 1)["status"], "paid_simulated")
        self.assertEqual(err(V.wallet_propose, s, MEENA, dict(kind="merchant_payout", payable_id=1)).code, "payable_not_found")


class TestImranScenario(unittest.TestCase):
    def test_journey(self):
        s = AppState()
        g = V.gig_summary(s, IMRAN); self.assertEqual(g["status"], "ok"); self.assertGreater(g["this_week"]["days_worked"] + g["last_week"]["days_worked"], 0)
        pl = V.gig_plan(s, IMRAN); cap = pl["plan"]["capacity_monthly"]; self.assertGreater(cap, 0); before = pl["goal"]["saved"]
        self.assertEqual(err(V.wallet_propose, s, IMRAN, dict(kind="savings_allocation", amount=cap + 1)).code, "above_safe_capacity")
        p = V.wallet_propose(s, IMRAN, dict(kind="savings_allocation", amount=1000, purpose="Laptop fund")); self.assertTrue(p["requires_confirmation"])
        self.assertEqual(V.gig_plan(s, IMRAN)["goal"]["saved"], before)                    # proposal alone changes nothing
        r = V.wallet_confirm(s, IMRAN, p["proposal_id"], "key-imran-01", True); V.wallet_confirm(s, IMRAN, p["proposal_id"], "key-imran-01", True)
        self.assertEqual(r["status"], "success"); after = V.gig_plan(s, IMRAN)["goal"]
        self.assertEqual(after["saved"], before + 1000); self.assertGreater(after["progress_pct"], 0)                         # replay did not double count
        self.assertEqual(V.wallet_view(s, IMRAN)["balances"]["savings"], 4000)
        self.assertLess(V.gig_scenario(s, IMRAN, 20)["stressed"]["capacity_monthly"], cap)
        self.assertIn("intent", V.ask(s, IMRAN, "What happens if my income drops by 20%?"))
        self.assertEqual(err(V.gig_scenario, s, IMRAN, 150).code, "invalid_scenario")


class TestPartner(unittest.TestCase):
    def test_aggregate_only_and_no_identifiers(self):
        s = AppState(); p = V.wallet_propose(s, IMRAN, dict(kind="savings_allocation", amount=500)); V.wallet_confirm(s, IMRAN, p["proposal_id"], "key-p-12345", True)
        m = V.partner_metrics(s, PARTNER); blob = json.dumps(m)
        for secret in ("demo-meena", "demo-imran", "Meena", "Imran", "txn_id", "T0000"):
            self.assertNotIn(secret, blob)
        self.assertEqual(m["live_demo_environment"]["simulated_wallet_actions"], 1); self.assertIn("Not Paytm data", m["synthetic_cohort"]["label"])


class TestAssistantEndpoint(unittest.TestCase):
    def test_validation_and_clarification(self):
        s = AppState()
        self.assertEqual(err(V.ask, s, MEENA, "hi").code, "invalid_question")
        self.assertTrue(V.ask(s, MEENA, "How much profit did I make?")["needs_clarification"])
        self.assertEqual(s.conversations[-1]["llm_provider"], "none")


if __name__ == "__main__":
    unittest.main()


class TestDemoJourney(unittest.TestCase):
    def test_register_sample_and_journey(self):
        from app.api import demo_accounts
        s = AppState()
        token, d = demo_accounts.register("merchant", "Ravi <script>")
        self.assertNotIn("<", d.name); self.assertEqual(demo_accounts.lookup(token), d)
        with self.assertRaises(ValueError): demo_accounts.register("partner", "Ravi")
        with self.assertRaises(ValueError): demo_accounts.register("gig", "x")

        @dataclass(frozen=True)
        class DU:
            user_id: str; role: str; name: str; is_demo: bool = True
        du = DU(d.user_id, "merchant", d.name)
        j = V.journey(s, du); self.assertEqual(j["next"]["key"], "profile"); self.assertTrue(j["sample_available"])
        V.onboard(s, du, dict(business_name="Ravi Store", category="grocery")); self.assertEqual(V.journey(s, du)["next"]["key"], "data")
        V.load_sample(s, du); j = V.journey(s, du); self.assertEqual(j["next"]["key"], "insights"); self.assertFalse(j["sample_available"])
        self.assertEqual(err(V.load_sample, s, du).code, "already_loaded")
        self.assertEqual(V.merchant_reconciliation(s, du)["summary"]["counts"]["short"], 1)
        self.assertGreater(V.wallet_view(s, du)["balances"]["main"], 0)
        self.assertEqual(err(V.load_sample, s, U("real-user", "merchant")).code, "demo_only")      # real accounts never get sample data

    def test_gig_sample_keeps_own_profile_and_gets_plan(self):
        s = AppState()

        @dataclass(frozen=True)
        class DU:
            user_id: str; role: str; name: str; is_demo: bool = True
        du = DU("demo-new-x", "gig", "Asha (demo)")
        V.onboard(s, du, dict(essentials=9000, existing_savings=1000, reserve_months=3))
        V.load_sample(s, du); pl = V.gig_plan(s, du)
        self.assertEqual(pl["plan"]["essentials"], 9000.0)          # her own essentials, not the sample's
        self.assertTrue(pl["goal"]["target"])                         # sample goal added because she set none
        self.assertEqual(V.journey(s, du)["steps"][1]["done"], True)
