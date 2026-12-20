import { useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { api, notifyDataChanged } from "../lib/api";
import JourneyBar from "../components/JourneyBar";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/useApi";
import { dayFull, inr, newKey } from "../lib/format";
import ReviewDialog from "../components/ReviewDialog";
import { Banner, ErrorBox, Field, Figure, PageTitle, Section, SimBadge, Spinner } from "../components/ui";

export default function Wallet() {
  const { me } = useAuth();
  const loc = useLocation();
  const merchant = me.role === "merchant";
  const w = useApi("/api/wallet");
  const opts = useApi(merchant ? "/api/merchant/cashflow?days=14" : "/api/gig/plan");
  const [payable, setPayable] = useState(loc.state?.payableId ?? "");
  const [amount, setAmount] = useState("");
  const [proposal, setProposal] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const key = useRef(null);

  useEffect(() => { if (!merchant && opts.data?.plan && amount === "") setAmount(String(Math.floor(opts.data.plan.recommended_monthly || 0))); }, [opts.data]); // eslint-disable-line

  async function propose(e) {
    e.preventDefault(); setError(null); setBusy(true);
    try {
      const body = merchant ? { kind: "merchant_payout", payable_id: Number(payable) } : { kind: "savings_allocation", amount: Number(amount), purpose: `Save for ${opts.data?.goal?.name ?? "my goal"}` };
      const p = await api("/api/wallet/propose", { method: "POST", body });
      key.current = newKey();           // one key per proposal: retrying a failed network call can never double-apply
      setResult(null); setProposal(p);
    } catch (err) { setError(err); } finally { setBusy(false); }
  }

  async function confirm() {
    setBusy(true); setError(null);
    try {
      const r = await api("/api/wallet/confirm", { method: "POST", body: { proposal_id: proposal.proposal_id, idempotency_key: key.current, confirmed: true } });
      setResult(r); notifyDataChanged();
    } catch (err) { setError(err); setProposal(null); } finally { setBusy(false); }
  }

  const close = () => { setProposal(null); setResult(null); setPayable(""); };
  const plan = opts.data?.plan;
  const goal = opts.data?.goal;
  const payables = merchant ? opts.data?.payout_plan ?? [] : [];

  return (
    <div>
      <PageTitle title="Wallet" sub="A simulated wallet for this demo. It shows how an insight could turn into a wallet action." />
      <JourneyBar />
      <div className="mt-4"><Banner tone="warn" title="Simulated wallet">Balances and transactions here are demo records. There is no connection to Paytm and no real payment is made.</Banner></div>
      {w.loading && <Spinner />}
      <div className="mt-4"><ErrorBox error={w.error} onRetry={w.reload} /></div>
      {w.data && (
        <>
          <div className="mt-6 grid gap-6 sm:grid-cols-3">
            <Figure label="Main pocket" value={inr(w.data.balances.main)} period="now" source="simulated ledger" />
            <Figure label="Savings pocket" value={inr(w.data.balances.savings)} period="now" source="simulated ledger" />
            <Figure label="Total" value={inr(w.data.balances.total)} period="now" source="simulated ledger" />
          </div>

          <Section title={merchant ? "Pay a bill from the demo wallet" : "Move money toward your goal"}>
            <form onSubmit={propose} className="grid max-w-md gap-4">
              {merchant ? (
                <Field label="Which payment?" hint="The amount comes from your saved payment, not from this form.">
                  {(id) => <select id={id} className="input" required value={payable} onChange={(e) => setPayable(e.target.value)}>
                    <option value="">Choose…</option>
                    {payables.map((p) => <option key={p.payable_id} value={p.payable_id}>{p.payee}, {inr(p.amount)}, due {dayFull(p.due_date)}</option>)}</select>}
                </Field>
              ) : (
                <Field label="Amount to set aside (₹)" hint={plan ? `Safe to save this month: ${inr(plan.capacity_monthly)}. Higher amounts are blocked so essentials stay covered.` : ""}>
                  {(id) => <input id={id} className="input" type="number" min="1" required value={amount} onChange={(e) => setAmount(e.target.value)} />}
                </Field>
              )}
              <ErrorBox error={error} />
              <button className="btn-primary" disabled={busy || (merchant ? !payable : !amount)}>Review action</button>
            </form>
            {!merchant && goal?.target && <p className="mt-3 text-sm text-muted">{goal.name}: {inr(goal.saved)} of {inr(goal.target)} saved ({goal.progress_pct}%).</p>}
          </Section>

          <Section title="Transaction history" right={<SimBadge />}>
            {w.data.history.length === 0 ? <p className="text-muted">No wallet activity yet.</p> : (
              <ul className="ledger">{w.data.history.slice(0, 15).map((e) => (
                <li key={e.entry_id} className="ledger-row grid-cols-[1fr_auto]" data-tone={e.direction === "debit" ? "warn" : "ok"}>
                  <span><span className="font-medium">{e.note}</span><span className="block text-xs text-muted">{e.pocket} pocket, {new Date(e.ts).toLocaleString("en-IN")}</span></span>
                  <span className={`num font-semibold ${e.direction === "debit" ? "text-short" : "text-ok"}`}>{e.direction === "debit" ? "−" : "+"}{inr(e.amount)}</span>
                </li>))}</ul>
            )}
          </Section>
          <Section title="Activity log" hint="Every step of a wallet action is recorded.">
            <ul className="ledger">{[...w.data.audit].reverse().map((a) => <li key={a.audit_id} className="ledger-row grid-cols-[1fr_auto]"><span>{a.event.replaceAll("_", " ")}</span><span className="text-xs text-muted">{new Date(a.ts).toLocaleString("en-IN")}</span></li>)}</ul>
          </Section>
        </>
      )}
      {proposal && <ReviewDialog proposal={proposal} busy={busy} result={result} onConfirm={confirm} onCancel={close}
        footer={merchant ? <Link to="/app/cashflow" className="btn-primary">Back to cash flow</Link> : <Link to="/app/home" className="btn-primary">See goal progress</Link>} />}
    </div>
  );
}
