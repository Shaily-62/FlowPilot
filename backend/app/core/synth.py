"""Deterministic SYNTHETIC demo data. Not real people or real Paytm data. Used for seeds, tests and sample CSVs."""
from __future__ import annotations
import csv, os, random
from datetime import date, timedelta
from decimal import Decimal

TODAY = date(2026, 12, 19)
LAST_DAY = date(2026, 12, 18)
FEE_RATE = Decimal("0.01")
SHORT_DAY, MISSING_DAY, DUP_DAY = date(2026, 12, 12), date(2026, 12, 5), date(2026, 12, 8)
SHORT_BY = Decimal("2000.00")


def meena(days: int = 60, seed: int = 7) -> dict:
    """Meena Tailors (demo). One settlement short by ₹2,000, one missing, one duplicate, one unusual expense."""
    rnd = random.Random(seed)
    sales, settlements, expenses = [], [], []
    tid = 1
    for k in range(days):
        d = LAST_DAY - timedelta(days=days - 1 - k)
        n = rnd.randint(9, 13) + (6 if d == SHORT_DAY else 0) + (3 if d.weekday() == 5 else 0)
        day_ids, gross = [], Decimal(0)
        for _ in range(n):
            amt = Decimal(rnd.choice([150, 250, 350, 450, 600, 800, 1200]))
            status = "refund" if rnd.random() < 0.02 else "success"
            sid = f"T{tid:05d}"; tid += 1
            sales.append(dict(txn_id=sid, date=d.isoformat(), amount=amt, payment_method=rnd.choices(["UPI", "card", "wallet", "cash"], [.7, .1, .1, .1])[0],
                              status=status, description=rnd.choice(["Blouse stitching", "Kurta", "Alteration", "Fabric", "Fitting"]), category="tailoring"))
            if status == "success":
                day_ids.append(sid); gross += amt
        if d == LAST_DAY:
            continue  # settles tomorrow
        fee = (gross * FEE_RATE).quantize(Decimal("0.01"))
        net = gross - fee
        if d == MISSING_DAY:
            continue
        if d == SHORT_DAY:
            net -= SHORT_BY
        row = dict(settlement_date=(d + timedelta(days=1)).isoformat(), net_amount=net, utr=f"UTR{d:%m%d}0001", gross_amount=gross, fee=fee, tax=Decimal("0.00"),
                   sales_date=d.isoformat(), txn_ids=day_ids)
        settlements.append(row)
        if d == DUP_DAY:
            settlements.append(dict(row))
    for k in range(days):
        d = LAST_DAY - timedelta(days=days - 1 - k)
        if k % 7 == 2:
            expenses.append(dict(date=d.isoformat(), amount=Decimal(rnd.randint(1800, 2600)), category="supplier", description="Fabric purchase", payee="Sharma Textiles"))
        if k % 10 == 4:
            expenses.append(dict(date=d.isoformat(), amount=Decimal(rnd.randint(300, 420)), category="utilities", description="Electricity bill"))
        if k % 5 == 1:
            expenses.append(dict(date=d.isoformat(), amount=Decimal(rnd.randint(150, 260)), category="food", description="Tea and snacks"))
        if k % 14 == 6:
            expenses.append(dict(date=d.isoformat(), amount=Decimal(rnd.randint(700, 900)), category="transport", description="Goods transport"))
    expenses.append(dict(date=(LAST_DAY - timedelta(days=9)).isoformat(), amount=Decimal("14500"), category="supplier", description="Fabric purchase bulk", payee="Unknown"))
    payables = [dict(payable_id=1, payee="Fabric supplier", amount=18000, due_date="2026-12-24", type="supplier", status="pending"),
                dict(payable_id=2, payee="Shop rent", amount=12000, due_date="2026-12-27", type="rent", status="pending")]
    return dict(name="Meena Tailors", persona="merchant", sales=sales, settlements=settlements, expenses=expenses, payables=payables,
                wallet_main=Decimal("8200.00"), buffer=10000.0)


def imran(days: int = 70, seed: int = 11) -> dict:
    """Imran (demo delivery rider). Variable weekly income, laptop goal."""
    rnd = random.Random(seed)
    earnings, personal = [], []
    for k in range(days):
        d = LAST_DAY - timedelta(days=days - 1 - k)
        week_factor = [1.0, 1.1, 0.7, 1.0, 0.85, 1.2][(k // 7) % 6]
        if rnd.random() < 0.14:
            continue
        gross = Decimal(int(rnd.uniform(650, 1050) * week_factor * (1.25 if d.weekday() >= 5 else 1)))
        inc = Decimal(rnd.choice([0, 0, 50, 100, 150])); ded = Decimal(rnd.choice([0, 0, 20, 40]))
        earnings.append(dict(date=d.isoformat(), platform="QuickBite", gross_amount=gross, incentive=inc, deduction=ded, net_amount=gross + inc - ded, trips=rnd.randint(10, 22)))
        if k % 2 == 0:
            personal.append(dict(date=d.isoformat(), amount=Decimal(rnd.randint(120, 260)), category="food", description="Lunch and tea"))
        if k % 6 == 0:
            personal.append(dict(date=d.isoformat(), amount=Decimal(rnd.randint(250, 400)), category="fuel", description="Petrol bike"))
    profile = dict(name="Imran", monthly_income=None, essentials=14000.0, existing_savings=6000.0, reserve_months=3,
                   goal=dict(name="Laptop", target=45000.0, saved=3000.0, target_date=date(2027, 6, 30)))
    return dict(name="Imran", persona="gig", earnings=earnings, personal_expenses=personal, profile=profile, wallet_main=Decimal("1800.00"))


def write_sample_csvs(out_dir: str) -> list[str]:
    """Write upload-ready CSVs for the demo scenarios."""
    os.makedirs(out_dir, exist_ok=True)
    m, i = meena(), imran()
    files = {
        "meena_sales.csv": (["txn_id", "date", "amount", "payment_method", "status", "description", "category"], m["sales"]),
        "meena_settlements.csv": (["settlement_date", "net_amount", "utr", "gross_amount", "fee", "tax", "sales_date", "txn_ids"], m["settlements"]),
        "meena_expenses.csv": (["date", "amount", "category", "description", "payee"], m["expenses"]),
        "imran_earnings.csv": (["date", "platform", "gross_amount", "incentive", "deduction", "net_amount", "trips"], i["earnings"]),
        "imran_expenses.csv": (["date", "amount", "category", "description"], i["personal_expenses"]),
    }
    paths = []
    for name, (cols, rows) in files.items():
        p = os.path.join(out_dir, name)
        with open(p, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f); w.writerow(cols)
            for r in rows:
                w.writerow([";".join(r[c]) if isinstance(r.get(c), list) else r.get(c, "") for c in cols])
        paths.append(p)
    return paths


def partner_cohort(seed: int = 3) -> dict:
    """Aggregate SYNTHETIC cohort for the partner console demo. Not Paytm data and not real users."""
    r = random.Random(seed)
    m, g = r.randint(40, 60), r.randint(110, 150)
    return dict(label="Synthetic demo cohort. Not Paytm data.", participating_merchants=m, participating_gig_workers=g,
                uploaded_statements=(m + g) * 2 + r.randint(0, 30), reconciliation_items_checked=m * r.randint(150, 220),
                forecasts_run=(m + g) * 3, recommendations_generated=(m + g) * 4, simulated_wallet_journeys=int((m + g) * 0.55),
                simulated_wallet_volume_inr=int((m + g) * 0.55) * r.randint(900, 1600), weekly_active_share=round(r.uniform(0.42, 0.61), 2))
