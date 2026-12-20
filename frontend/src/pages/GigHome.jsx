import { useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAuth } from "../lib/auth";
import JourneyBar from "../components/JourneyBar";
import { useApi } from "../lib/useApi";
import { inr, shortInr } from "../lib/format";
import { Badge, Banner, Empty, ErrorBox, Figure, LinkButton, PageTitle, Section, Spinner } from "../components/ui";

const VAR = { low: "Steady", moderate: "Some ups and downs", high: "Large ups and downs", unknown: "Not enough data" };

export default function GigHome() {
  const { me } = useAuth();
  const sum = useApi("/api/gig/summary");
  const plan = useApi("/api/gig/plan");
  const [pct, setPct] = useState(20);
  const sc = useApi(`/api/gig/scenario?income_drop_pct=${pct}`);
  const s = sum.data, p = plan.data?.plan, g = plan.data?.goal;
  const weekly = s?.weekly_net_history?.map((v, i, a) => ({ week: a.length - i === 1 ? "last week" : `${a.length - i} wks ago`, net: v })) ?? [];
  const src = "your uploaded earnings";

  return (
    <div>
      <PageTitle title={`Hi ${me.name.replace(" (demo)", "")}`} sub="Your earnings, and what is safe to save." />
      <JourneyBar />
      {sum.loading && <Spinner />}
      <div className="mt-4"><ErrorBox error={sum.error} onRetry={sum.reload} /></div>
      {s?.status === "needs_files" && <div className="mt-6"><Empty title="No earnings yet" action={<LinkButton to="/app/upload">Upload earnings</LinkButton>}>{s.message}</Empty></div>}

      {s?.status === "ok" && (<>
        <div className="mt-6 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
          <Figure label="Earned this week" value={inr(s.this_week.net)} period={`${s.this_week.days_worked} days worked so far (Mon to today)`} source={src} />
          <Figure label="Earned last week" value={inr(s.last_week.net)} period={`${s.last_week.days_worked} days worked`} source={src} />
          <Figure label="Typical week" value={inr(s.stats.mean)} period={`Average of the last ${s.stats.weeks} weeks`} source={src} />
          <Figure label="A slow week" value={inr(s.stats.p25)} period="1 in 4 weeks is this low or lower" source={src} />
        </div>
        <p className="mt-2 text-sm text-muted">Your income is: <strong>{VAR[s.stats.volatility]}</strong>. This week includes incentives and deductions shown in your statements ({inr(s.this_week.incentives)} and {inr(s.this_week.deductions)}).</p>

        <Section title="Weekly earnings" hint="Net amount after incentives and deductions">
          <div className="h-60 bg-white p-2" role="img" aria-label="Bar chart of weekly net earnings">
            <ResponsiveContainer width="100%" height="100%"><BarChart data={weekly}><CartesianGrid strokeDasharray="3 3" vertical={false} /><XAxis dataKey="week" minTickGap={12} /><YAxis tickFormatter={shortInr} width={52} /><Tooltip formatter={(v) => inr(v)} /><Bar dataKey="net" name="Net earnings" fill="#00BAF2" /></BarChart></ResponsiveContainer>
          </div>
          {s.forecast.next_week !== null && <details className="mt-3 text-sm"><summary className="cursor-pointer font-medium">Next week: about {inr(s.forecast.next_week)} (range {inr(s.forecast.low)} to {inr(s.forecast.high)})</summary>
            <p className="mt-1 text-muted">Method: {s.forecast.method}. {s.forecast.limitations.join(" ")}</p></details>}
        </Section>

        <Section title="Your usual spending" hint="Last 30 days, from your uploaded personal expenses">
          {s.personal_expenses_30d.total === 0 ? <p className="text-muted">No expenses recorded.</p> : (
            <ul className="ledger">{Object.entries(s.personal_expenses_30d.by_category).sort((a, b) => b[1] - a[1]).map(([k, v]) => <li key={k} className="ledger-row grid-cols-[1fr_auto]"><span className="capitalize">{k}</span><span className="num font-semibold">{inr(v)}</span></li>)}</ul>)}
        </Section>
      </>)}

      <Section title={g?.name ? `Saving for ${g.name}` : "Savings goal"} right={<Link to="/app/wallet" className="btn-primary">Review a savings step</Link>}>
        {plan.loading && <Spinner />}
        <ErrorBox error={plan.error} onRetry={plan.reload} />
        {p && (<>
          {g?.target > 0 && <div className="mb-4">
            <div className="flex justify-between text-sm"><span>{inr(g.saved)} saved</span><span>Goal {inr(g.target)}</span></div>
            <div className="mt-1 h-3 overflow-hidden rounded bg-rule" role="progressbar" aria-valuenow={Math.round(g.progress_pct)} aria-valuemin={0} aria-valuemax={100} aria-label="Goal progress"><div className="h-full bg-ok" style={{ width: `${Math.min(100, g.progress_pct)}%` }} /></div>
            <p className="mt-1 text-sm text-muted">{g.progress_pct}% of the way{g.target_date ? `, target ${g.target_date}` : ""}</p></div>}
          <div className="grid gap-6 sm:grid-cols-3">
            <Figure label="Safe to save each month" value={inr(p.capacity_monthly)} period="after essentials and emergency reserve" source="your profile and earnings" />
            <Figure label="Suggested this month" value={inr(p.recommended_monthly)} tone={p.on_track ? "ok" : undefined} period={p.months_to_goal ? `Reaches the goal in about ${p.months_to_goal} months` : "Nothing to add right now"} />
            <Figure label="Your date needs" value={p.required_monthly ? inr(p.required_monthly) : "—"} period="per month to finish by your target date" />
          </div>
          {p.warnings.map((w) => <div key={w} className="mt-4"><Banner tone="warn">{w}</Banner></div>)}
          <details className="mt-4 text-sm" open><summary className="cursor-pointer font-medium">How we worked this out</summary><ol className="ledger mt-2">{p.steps.map((x) => <li key={x} className="ledger-row grid-cols-1">{x}</li>)}</ol>
            <p className="mt-2 text-muted">{p.assumptions.join(" ")}</p></details>
        </>)}
      </Section>

      <Section title="What if my income drops?" hint="Essentials stay covered first. Only the amount for goals shrinks.">
        <label className="label" htmlFor="drop">Income drops by {pct}%</label>
        <input id="drop" type="range" min="0" max="50" step="5" value={pct} onChange={(e) => setPct(Number(e.target.value))} className="w-full max-w-md" />
        {sc.data?.stressed && (
          <div className="mt-3 grid max-w-md grid-cols-[1fr_auto] gap-x-6 gap-y-1 border-t border-rule bg-white p-4 text-sm">
            <span className="text-muted">Safe to save now</span><span className="num">{inr(sc.data.base.capacity_monthly)}</span>
            <span className="text-muted">Safe to save after the drop</span><span className="num font-semibold">{inr(sc.data.stressed.capacity_monthly)}</span>
            <span className="text-muted">Months to reach the goal</span><span className="num">{sc.data.stressed.months_to_goal ?? "Not reachable yet"}</span>
            {sc.data.stressed.warnings[0] && <span className="col-span-2 mt-1 text-sim">{sc.data.stressed.warnings[0]}</span>}
          </div>)}
      </Section>
    </div>
  );
}
