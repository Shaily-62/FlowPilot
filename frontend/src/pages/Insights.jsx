import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useApi } from "../lib/useApi";
import { dayFull, inr } from "../lib/format";
import { Badge, Empty, ErrorBox, PageTitle, Section, Spinner, recommendationLink } from "../components/ui";

const CATEGORIES = ["rent", "supplier", "salary", "utilities", "transport", "fuel", "food", "repair", "other"];
const STATUS_LABEL = { new: "New", viewed: "Seen", accepted: "Accepted", dismissed: "Dismissed", done: "Done" };

function CategoryCheck() {
  const [text, setText] = useState("");
  const [res, setRes] = useState(null);
  const [fix, setFix] = useState("");
  const [err, setErr] = useState(null);
  async function run(correct) {
    setErr(null);
    try { setRes(await api("/api/classify", { method: "POST", body: { text, correct_to: correct || null } })); } catch (e) { setErr(e); }
  }
  return (
    <div className="max-w-xl">
      <form onSubmit={(e) => { e.preventDefault(); run(); }} className="flex gap-2">
        <input className="input" aria-label="Expense description" placeholder="e.g. Shop rent December" value={text} onChange={(e) => setText(e.target.value)} />
        <button className="btn-quiet" disabled={!text.trim()}>Check</button>
      </form>
      <ErrorBox error={err} />
      {res && (
        <div className="mt-3 rounded-md border border-rule bg-white p-3 text-sm">
          <p><span className="font-semibold capitalize">{res.category.replace("_", " ")}</span> <span className="text-muted">({Math.round(res.confidence * 100)}% sure)</span></p>
          <p className="text-muted">{res.explanation}</p>
          {res.category === "needs_review" && <p className="mt-1 font-medium">Not sure enough to choose. Pick the right category below.</p>}
          <div className="mt-2 flex gap-2">
            <select className="input max-w-[12rem]" aria-label="Correct category" value={fix} onChange={(e) => setFix(e.target.value)}><option value="">Correct it…</option>{CATEGORIES.map((c) => <option key={c} value={c}>{c}</option>)}</select>
            <button className="btn-quiet" disabled={!fix} onClick={() => run(fix)}>Save correction</button>
          </div>
          {res.feedback_recorded && <p className="mt-2 text-ok">Saved. The model learns from your correction.</p>}
        </div>
      )}
    </div>
  );
}

export default function Insights() {
  const { me } = useAuth();
  const recs = useApi("/api/recommendations");
  const anomalies = useApi(me.role === "merchant" ? "/api/merchant/anomalies" : null);
  async function setStatus(id, status) { await api(`/api/recommendations/${id}`, { method: "PATCH", body: { status } }); recs.reload(); }
  async function review(index, status) { await api(`/api/merchant/anomalies/${index}`, { method: "PATCH", body: { status } }); anomalies.reload(); }

  return (
    <div>
      <PageTitle title="Insights" sub="Suggestions based on your records. Each one shows why, and the evidence behind it." />
      <Section title="Recommendations">
        {recs.loading ? <Spinner /> : <ErrorBox error={recs.error} onRetry={recs.reload} />}
        {recs.data?.length === 0 && <Empty title="No recommendations yet" action={<Link to="/app/upload" className="btn-primary">Upload your records</Link>}>Upload your records and FlowPilot will suggest what to check or do next.</Empty>}
        <ul className="ledger">{recs.data?.map((r) => (
          <li key={r.recommendation_id} data-tone={r.type.includes("short") || r.type === "settlement_difference" || r.type === "buffer_alert" ? "short" : "info"} className="ledger-row grid-cols-1">
            <div className="flex flex-wrap items-baseline justify-between gap-2"><span className="font-semibold">{r.title}</span><Badge tone={r.status === "new" ? "info" : "neutral"}>{STATUS_LABEL[r.status]}</Badge></div>
            <p className="text-sm">{r.reason}</p>
            <details className="text-sm"><summary className="cursor-pointer font-medium">Evidence and confidence ({Math.round(r.confidence * 100)}%)</summary>
              <ul className="mt-1 list-disc pl-5 text-muted">{r.evidence.map((e) => <li key={e}>{e}</li>)}</ul>
              <p className="mt-1 text-muted">Source: {r.source.replaceAll("_", " ")}. Created {new Date(r.created_at).toLocaleString("en-IN")}.</p></details>
            <div className="flex flex-wrap gap-2">
              {recommendationLink(r) && <Link to={recommendationLink(r)[0]} className="btn-primary" onClick={() => r.status === "new" && setStatus(r.recommendation_id, "viewed")}>{recommendationLink(r)[1]}</Link>}
              {r.status !== "accepted" && <button className="btn-quiet" onClick={() => setStatus(r.recommendation_id, "accepted")}>Mark as accepted</button>}
              {r.status !== "dismissed" && <button className="btn-quiet" onClick={() => setStatus(r.recommendation_id, "dismissed")}>Dismiss</button>}
            </div>
          </li>))}</ul>
      </Section>

      {me.role === "merchant" && (
        <Section title="Unusual expenses" hint="Compared with your own history. Unusual does not mean wrong.">
          {anomalies.loading ? <Spinner /> : anomalies.data?.items?.length === 0 ? <p className="text-muted">Nothing unusual among {anomalies.data.records_checked} expense records.</p> : (
            <ul className="ledger">{anomalies.data?.items?.map((a) => (
              <li key={a.index} data-tone="warn" className="ledger-row grid-cols-1">
                <div className="flex flex-wrap items-baseline justify-between gap-2"><span className="font-semibold capitalize">{a.category}, {inr(a.amount)}</span><span className="text-sm text-muted">{dayFull(a.date)}</span></div>
                <ul className="list-disc pl-5 text-sm">{a.reasons.map((r) => <li key={r}>{r}</li>)}</ul>
                <div className="flex items-center gap-2"><Badge tone="neutral">{a.review_status}</Badge>
                  <button className="btn-quiet" onClick={() => review(a.index, "reviewed")}>It is fine</button><button className="btn-quiet" onClick={() => review(a.index, "dismissed")}>Dismiss</button></div>
              </li>))}</ul>)}
        </Section>
      )}
      <Section title="Check an expense category" hint="Type a description and see how it would be sorted. Corrections teach the model."><CategoryCheck /></Section>
    </div>
  );
}
