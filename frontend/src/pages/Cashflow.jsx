import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useNavigate } from "react-router-dom";
import { useApi } from "../lib/useApi";
import { day, dayFull, inr, shortInr } from "../lib/format";
import { Badge, Banner, Empty, ErrorBox, Figure, LinkButton, PageTitle, Section, Spinner } from "../components/ui";

export default function Cashflow() {
  const { data: d, error, loading, reload } = useApi("/api/merchant/cashflow?days=14");
  const nav = useNavigate();
  if (loading) return <Spinner />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (d.status !== "ok") return <div><PageTitle title="Cash flow" /><div className="mt-6"><Empty title="Not enough sales to project cash flow" action={<LinkButton to="/app/upload">Upload sales</LinkButton>}>{d.message}</Empty></div></div>;

  return (
    <div>
      <PageTitle title="Cash flow and payments" sub="Your wallet balance over the next 14 days if you pay every bill on its due date." />
      <div className="mt-5">
        {d.alert ? <Banner tone="short" title={d.alert.kind === "already_below_buffer" ? "Your wallet is already below your safety buffer" : "A payment may take you below your safety buffer"}>{d.alert.message} Lowest point: {inr(d.alert.lowest_balance)} on {dayFull(d.alert.lowest_date)}.</Banner>
          : <Banner tone="ok" title="Your balance stays above your buffer for the next 14 days" />}
      </div>

      <div className="mt-6 grid gap-6 sm:grid-cols-3">
        <Figure label="Wallet balance now" value={inr(d.wallet_balance)} period="today" source="simulated demo wallet" />
        <Figure label="Safety buffer" value={inr(d.buffer)} period="your setting" />
        <Figure label="Expected card and UPI inflows" value={d.expected_inflows.forecast_model.replaceAll("_", " ")} period={`Forecast minus ${(d.expected_inflows.fee_rate * 100).toFixed(2)}% observed fee, received a day later`} />
      </div>

      <Section title="Projected wallet balance" hint="Dashed line is your safety buffer">
        <div className="h-72 bg-white p-2" role="img" aria-label="Line chart of projected wallet balance against the safety buffer">
          <ResponsiveContainer width="100%" height="100%"><LineChart data={d.projection}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="date" tickFormatter={day} minTickGap={24} /><YAxis tickFormatter={shortInr} width={52} /><Tooltip labelFormatter={dayFull} formatter={(v) => inr(v)} />
            <ReferenceLine y={d.buffer} stroke="#B3261E" strokeDasharray="5 4" label={{ value: "Buffer", position: "insideTopLeft", fill: "#B3261E", fontSize: 12 }} />
            <Line dataKey="balance" name="Balance" stroke="#002E6E" strokeWidth={2} dot={false} /></LineChart></ResponsiveContainer>
        </div>
      </Section>

      <Section title="Payment plan" hint="Dates are suggestions inside each bill's usual grace period. Nothing is paid automatically.">
        {d.payout_plan.length === 0 ? <p className="text-muted">No pending payments.</p> : (
          <ul className="ledger">{d.payout_plan.map((p) => (
            <li key={p.payable_id} data-tone={p.buffer_breach ? "short" : "ok"} className="ledger-row grid-cols-1">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-semibold">{p.payee} <span className="num">{inr(p.amount)}</span></span>
                <span className="text-sm text-muted">Due {dayFull(p.due_date)}. Suggested: {dayFull(p.recommended_date)}{p.shift_days ? ` (+${p.shift_days} days)` : ""}</span>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-sm">
                {p.buffer_breach ? <Badge tone="short">Not affordable on the due date</Badge> : <Badge tone="ok">Keeps you above the buffer</Badge>}
                {!p.can_pay_now_from_wallet && <Badge tone="warn">Wallet balance is below this amount today</Badge>}
              </div>
              {p.option && <p className="text-sm">{p.option}</p>}
              <details className="text-sm"><summary className="cursor-pointer font-medium">Show the evidence</summary><ul className="mt-1 list-disc pl-5 text-muted">{p.evidence.map((e) => <li key={e}>{e}</li>)}</ul></details>
              <div><button className="btn-quiet" disabled={!p.can_pay_now_from_wallet} onClick={() => nav("/app/wallet", { state: { payableId: p.payable_id } })}>Review payment in wallet</button>
                {!p.can_pay_now_from_wallet && <span className="ml-2 text-sm text-muted">Not enough balance to start this payment.</span>}</div>
            </li>))}</ul>
        )}
      </Section>
      <Section title="Assumptions"><ul className="list-disc pl-5 text-sm text-muted">{d.assumptions.map((a) => <li key={a}>{a}</li>)}</ul></Section>
    </div>
  );
}
