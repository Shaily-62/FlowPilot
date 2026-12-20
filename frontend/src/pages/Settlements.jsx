import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useApi } from "../lib/useApi";
import { dayFull, inr } from "../lib/format";
import { Badge, Banner, Empty, ErrorBox, LinkButton, PageTitle, Section, Spinner } from "../components/ui";

const LABEL = { matched: "Matches", probable: "Probable match", short: "Lower than expected", excess: "Higher than expected", missing_settlement: "No settlement found", unmatched_settlement: "No matching sales", duplicate_settlement: "Repeated reference", needs_review: "Needs review" };
const TONE = { matched: "ok", probable: "ok", short: "short", excess: "warn", missing_settlement: "warn", unmatched_settlement: "warn", duplicate_settlement: "warn", needs_review: "warn" };

export default function Settlements() {
  const { data: d, error, loading, reload } = useApi("/api/merchant/reconciliation");
  const [onlyIssues, setOnlyIssues] = useState(true);
  const nav = useNavigate();
  if (loading) return <Spinner />;
  if (error) return <ErrorBox error={error} onRetry={reload} />;
  if (d.status !== "ok") return <div><PageTitle title="Settlements" /><div className="mt-6"><Empty title="Add both files to compare" action={<LinkButton to="/app/upload">Upload files</LinkButton>}>{d.message}</Empty></div></div>;
  const items = d.items.filter((i) => !onlyIssues || !["matched", "probable"].includes(i.status));
  const c = d.summary.counts;

  return (
    <div>
      <PageTitle title="Settlements" sub={`Sales compared with settlement statements, as of ${dayFull(d.as_of)}.`} />
      <div className="mt-5"><Banner tone={d.summary.issues ? "warn" : "ok"} title={d.summary.issues ? `${d.summary.issues} item${d.summary.issues > 1 ? "s" : ""} to check` : "Everything matches"}>
        {Object.entries(c).map(([k, v]) => `${v} ${LABEL[k].toLowerCase()}`).join(", ")}. A difference is a prompt to look, not a conclusion about loss or error.</Banner></div>
      <div className="mt-4 flex gap-2" role="group" aria-label="Filter">
        <button className={onlyIssues ? "btn-primary" : "btn-quiet"} aria-pressed={onlyIssues} onClick={() => setOnlyIssues(true)}>Needs attention</button>
        <button className={!onlyIssues ? "btn-primary" : "btn-quiet"} aria-pressed={!onlyIssues} onClick={() => setOnlyIssues(false)}>All ({d.items.length})</button>
      </div>
      <Section title={onlyIssues ? "Items to check" : "All settlements"}>
        {items.length === 0 ? <p className="text-muted">Nothing here.</p> : (
          <ul className="ledger">{items.map((i, n) => (
            <li key={i.settlement_ref ?? `m${n}`} data-tone={i.status === "short" ? "short" : TONE[i.status] === "ok" ? "ok" : "warn"} className="ledger-row grid-cols-1">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span className="font-semibold">{i.settlement_ref ?? `Sales on ${dayFull(i.sales_dates[0])}`}</span>
                <Badge tone={TONE[i.status]}>{LABEL[i.status]}</Badge>
              </div>
              {i.expected_net !== null && (
                <div className="grid max-w-md grid-cols-[1fr_auto] gap-x-6 text-sm">
                  <span className="text-muted">Expected</span><span className="num">{inr(i.expected_net)}</span>
                  <span className="text-muted">Received</span><span className="num">{inr(i.received_net)}</span>
                  <span className="font-semibold">Difference</span><span className={`num font-semibold ${i.difference < 0 ? "text-short" : ""}`}>{inr(i.difference, { sign: true })}</span>
                </div>)}
              <details className="text-sm"><summary className="cursor-pointer font-medium">Evidence ({i.matched_txn_ids.length} sales matched{i.unmatched_txn_ids.length ? `, ${i.unmatched_txn_ids.length} unmatched` : ""})</summary>
                <ul className="mt-1 list-disc pl-5 text-muted">{i.evidence.map((e) => <li key={e}>{e}</li>)}</ul>
                {i.unmatched_txn_ids.length > 0 && <p className="mt-1 text-muted">Unmatched IDs: {i.unmatched_txn_ids.slice(0, 12).join(", ")}</p>}
                <p className="mt-1 text-muted">Match confidence: {Math.round(i.confidence * 100)}%</p></details>
              {i.status !== "matched" && i.status !== "probable" && <div><button className="btn-quiet" onClick={() => nav("/app/assistant", { state: { ask: "Which settlements are pending? Why is the received amount lower than expected?" } })}>Ask why</button></div>}
            </li>))}</ul>
        )}
      </Section>
    </div>
  );
}
