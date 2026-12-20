import { useState } from "react";
import { Link } from "react-router-dom";
import { api, notifyDataChanged } from "../lib/api";
import { useApi } from "../lib/useApi";
import { ErrorBox } from "./ui";

/** The real sequence of the product: profile, records, insights, wallet. Shows the next step and links straight to it. */
export default function JourneyBar() {
  const j = useApi("/api/journey");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  if (!j.data || j.data.steps.every((s) => s.done)) return null;

  async function loadSample() {
    setBusy(true); setErr(null);
    try { await api("/api/demo/load-sample", { method: "POST" }); notifyDataChanged(); } catch (e) { setErr(e); } finally { setBusy(false); }
  }
  const { steps, next, sample_available: sample } = j.data;
  return (
    <section aria-label="Your progress" className="panel mt-5 border-cyan/50 bg-cyan-soft/40">
      <ol className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
        {steps.map((s, i) => (
          <li key={s.key} className="flex items-center gap-2">
            <span className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${s.done ? "bg-ok text-white" : s === next ? "bg-brand text-white" : "bg-rule text-brand"}`} aria-hidden>{s.done ? "✓" : i + 1}</span>
            <span className={s === next ? "font-semibold" : s.done ? "text-muted" : ""}>{s.label}<span className="sr-only">{s.done ? " (done)" : s === next ? " (next)" : ""}</span></span>
          </li>
        ))}
      </ol>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        {next && <Link to={next.to} className="btn-primary">{next.label}</Link>}
        {sample && next?.key === "data" && <button className="btn-quiet" disabled={busy} onClick={loadSample}>{busy ? "Loading…" : "Or load synthetic sample data"}</button>}
      </div>
      <div className="mt-2"><ErrorBox error={err} /></div>
    </section>
  );
}
