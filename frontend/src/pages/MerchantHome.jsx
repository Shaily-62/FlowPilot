import { useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router-dom";
import { useAuth } from "../lib/auth";
import JourneyBar from "../components/JourneyBar";
import { useApi } from "../lib/useApi";
import { day, inr, shortInr } from "../lib/format";
import { Empty, ErrorBox, Figure, LinkButton, PageTitle, Section, Spinner, recommendationLink } from "../components/ui";

const PERIODS = ["today", "this week", "last week", "this month", "last month"];

export default function MerchantHome() {
  const { me } = useAuth();
  const [period, setPeriod] = useState("this month");
  const sum = useApi(`/api/merchant/summary?period=${encodeURIComponent(period)}`);
  const fc = useApi("/api/merchant/forecast?horizon=14");
  const recs = useApi("/api/recommendations");
  const s = sum.data;
  const src = "your imported records";

  const series = fc.data?.status === "ok"
    ? [...fc.data.history.map((h) => ({ date: h.date, actual: h.value })), ...fc.data.forecast.map((f) => ({ date: f.date, forecast: f.value }))]
    : [];
  const methods = s ? Object.entries(s.payment_methods).map(([name, value]) => ({ name, value })) : [];

  return (
    <div>
      <PageTitle title={`Hi ${me.name.replace(" (demo)", "")}`} sub="Sales, expenses and what is coming next." />
      <JourneyBar />
      <div className="mt-5 flex flex-wrap items-center gap-2" role="group" aria-label="Period">
        {PERIODS.map((p) => <button key={p} className={p === period ? "btn-primary" : "btn-quiet"} aria-pressed={p === period} onClick={() => setPeriod(p)}>{p}</button>)}
      </div>

      {sum.loading && <Spinner />}
      <div className="mt-4"><ErrorBox error={sum.error} onRetry={sum.reload} /></div>
      {s && !s.has_data && <div className="mt-6"><Empty title="No sales yet" action={<LinkButton to="/app/upload">Upload a sales file</LinkButton>}>Upload a sales CSV to see revenue, expenses and forecasts here.</Empty></div>}
      {s?.has_data && (
        <>
          <div className="mt-6 grid gap-6 sm:grid-cols-3">
            <Figure label="Sales received" value={inr(s.gross_revenue)} period={`${s.period_label}, ${s.transactions} sales`} source={src} />
            <Figure label="Expenses recorded" value={inr(s.expenses)} period={`${s.period_label}, ${s.expense_records} records`} source={src} />
            <Figure label="Net cash flow" value={inr(s.net_cash_flow)} tone={s.net_cash_flow < 0 ? "short" : "ok"} period={`${s.period_label}. Sales minus refunds minus expenses`} source={src} />
          </div>
          <p className="mt-2 text-sm text-muted">Net cash flow is not accounting profit. It leaves out payment fees, tax and anything you have not recorded.</p>

          <Section title="Sales by payment method" hint={s.period_label}>
            {methods.length ? (
              <div className="h-56 bg-white p-2" role="img" aria-label="Bar chart of sales by payment method">
                <ResponsiveContainer width="100%" height="100%"><BarChart data={methods}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="name" /><YAxis tickFormatter={shortInr} width={52} /><Tooltip formatter={(v) => inr(v)} /><Bar dataKey="value" name="Sales" fill="#00BAF2" /></BarChart></ResponsiveContainer>
              </div>
            ) : <p className="text-muted">No sales in this period.</p>}
          </Section>

          <Section title="Daily sales forecast" hint="Last 28 days and the next 14 days">
            {fc.loading ? <Spinner /> : series.length ? (
              <>
                <div className="h-64 bg-white p-2" role="img" aria-label="Line chart of daily sales and forecast">
                  <ResponsiveContainer width="100%" height="100%"><LineChart data={series}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="date" tickFormatter={day} minTickGap={28} /><YAxis tickFormatter={shortInr} width={52} /><Tooltip labelFormatter={day} formatter={(v) => inr(v)} />
                    <Line dataKey="actual" name="Actual" stroke="#002E6E" dot={false} strokeWidth={2} /><Line dataKey="forecast" name="Forecast" stroke="#00BAF2" strokeDasharray="5 4" dot={false} strokeWidth={2} /></LineChart></ResponsiveContainer>
                </div>
                <details className="mt-3 text-sm">
                  <summary className="cursor-pointer font-medium">How reliable is this?</summary>
                  <div className="mt-2 space-y-1 text-muted">
                    <p>Method: {fc.data.model.replaceAll("_", " ")}. {fc.data.beats_baseline === true ? "Beat the simple same-weekday average on a recent test." : fc.data.beats_baseline === false ? "Did not beat the simple average." : "This is the simple same-weekday average."}</p>
                    {Object.entries(fc.data.metrics).map(([m, v]) => <p key={m}>{m.replaceAll("_", " ")}: error {(v.wape * 100).toFixed(1)}% on the last {fc.data.holdout_days} days (average {inr(v.mae)} per day)</p>)}
                    <ul className="list-disc pl-5">{fc.data.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
                  </div>
                </details>
              </>
            ) : <p className="text-muted">Upload at least two weeks of sales to see a forecast.</p>}
          </Section>

          <Section title="Where expenses went" hint={s.period_label}>
            {Object.keys(s.expense_categories).length ? (
              <ul className="ledger">{Object.entries(s.expense_categories).sort((a, b) => b[1] - a[1]).map(([k, v]) => <li key={k} className="ledger-row grid-cols-[1fr_auto]"><span className="capitalize">{k}</span><span className="num font-semibold">{inr(v)}</span></li>)}</ul>
            ) : <p className="text-muted">No expenses recorded in this period.</p>}
          </Section>
        </>
      )}

      <Section title="Worth a look" right={<Link to="/app/insights" className="text-sm font-medium text-action-dark underline">All insights</Link>}>
        {recs.loading ? <Spinner /> : recs.data?.length ? (
          <ul className="ledger">{recs.data.filter((r) => r.status === "new").slice(0, 3).map((r) => (
            <li key={r.recommendation_id} data-tone={r.type.includes("short") || r.type === "settlement_difference" || r.type === "buffer_alert" ? "short" : "info"} className="ledger-row grid-cols-1"><span className="font-semibold">{r.title}</span><span className="text-sm text-muted">{r.reason}</span>{recommendationLink(r) && <Link to={recommendationLink(r)[0]} className="text-sm font-medium text-action-dark underline">{recommendationLink(r)[1]}</Link>}</li>))}</ul>
        ) : <p className="text-muted">Nothing needs attention right now.</p>}
      </Section>
    </div>
  );
}
