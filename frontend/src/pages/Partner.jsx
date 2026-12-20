import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useApi } from "../lib/useApi";
import { inr } from "../lib/format";
import { Banner, ErrorBox, Figure, PageTitle, Section, Spinner } from "../components/ui";

export default function Partner() {
  const { data: d, loading, error, reload } = useApi("/api/partner/metrics");
  if (loading) return <Spinner />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  const c = d.synthetic_cohort, l = d.live_demo_environment;
  const bars = [["Merchants", c.participating_merchants], ["Gig workers", c.participating_gig_workers], ["Statements uploaded", c.uploaded_statements], ["Forecasts run", c.forecasts_run], ["Recommendations", c.recommendations_generated], ["Wallet journeys (simulated)", c.simulated_wallet_journeys]].map(([name, value]) => ({ name, value }));
  return (
    <div>
      <PageTitle title="Impact console" sub="Aggregate adoption and wallet-journey metrics. Individual records are never shown here." />
      <div className="mt-4"><Banner tone="warn" title="Demo data">{c.label} Wallet activity is simulated.</Banner></div>

      <Section title="Synthetic demo cohort" hint="Generated to show how the console would read. Not Paytm data.">
        <div className="grid gap-6 sm:grid-cols-3">
          <Figure label="Participating merchants" value={c.participating_merchants} period="demo cohort" source="synthetic" />
          <Figure label="Participating gig workers" value={c.participating_gig_workers} period="demo cohort" source="synthetic" />
          <Figure label="Weekly active share" value={`${Math.round(c.weekly_active_share * 100)}%`} period="demo cohort" source="synthetic" />
          <Figure label="Settlement items checked" value={c.reconciliation_items_checked.toLocaleString("en-IN")} period="demo cohort" source="synthetic" />
          <Figure label="Simulated wallet journeys" value={c.simulated_wallet_journeys} period="demo cohort" source="synthetic" />
          <Figure label="Simulated wallet volume" value={inr(c.simulated_wallet_volume_inr)} period="demo cohort, simulated ledger" source="synthetic" />
        </div>
        <div className="mt-6 h-72 bg-white p-2" role="img" aria-label="Bar chart of demo cohort activity">
          <ResponsiveContainer width="100%" height="100%"><BarChart data={bars} layout="vertical" margin={{ left: 40 }}><CartesianGrid strokeDasharray="3 3" horizontal={false} /><XAxis type="number" /><YAxis type="category" dataKey="name" width={150} /><Tooltip /><Bar dataKey="value" name="Count" fill="#00BAF2" /></BarChart></ResponsiveContainer>
        </div>
      </Section>

      <Section title="This running prototype" hint="Counts of activity in this environment only">
        <ul className="ledger">{[["Merchant accounts", l.merchants], ["Gig-worker accounts", l.gig_workers], ["Confirmed uploads", l.confirmed_uploads], ["Recommendations generated", l.recommendations], ["Assistant questions", l.assistant_questions], ["Simulated wallet actions", l.simulated_wallet_actions], ["Simulated wallet volume", inr(l.simulated_wallet_volume_inr)]].map(([k, v]) => <li key={k} className="ledger-row grid-cols-[1fr_auto]"><span>{k}</span><span className="num font-semibold">{v}</span></li>)}</ul>
      </Section>
    </div>
  );
}
