import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Badge, PageTitle } from "../components/ui";

const SUGGEST = {
  merchant: ["How much profit did I make this month?", "Why did my sales fall this week?", "Which settlements are pending?", "Show unusual expenses"],
  gig: ["How much did I earn this week?", "How much can I safely save?", "Am I on track to buy my laptop?", "What happens if my income drops by 20%?"],
};

export default function Assistant() {
  const { me } = useAuth();
  const loc = useLocation();
  const [msgs, setMsgs] = useState([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef(null);
  const sentInitial = useRef(false);

  async function ask(text) {
    const question = text.trim();
    if (question.length < 3) return;
    setMsgs((m) => [...m, { role: "user", text: question }]); setQ(""); setBusy(true);
    try { const r = await api("/api/assistant", { method: "POST", body: { question } }); setMsgs((m) => [...m, { role: "bot", r }]); }
    catch (e) { setMsgs((m) => [...m, { role: "bot", error: e.message }]); }
    finally { setBusy(false); }
  }

  useEffect(() => { if (loc.state?.ask && !sentInitial.current) { sentInitial.current = true; ask(loc.state.ask); } }, []); // eslint-disable-line
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs]);

  return (
    <div className="flex min-h-[70vh] flex-col">
      <PageTitle title="Ask about your money" sub="Answers use only your own records. The numbers are calculated by the app, and each answer shows its period and working." />
      <div className="mt-4 flex flex-wrap gap-2">{SUGGEST[me.role]?.map((s) => <button key={s} className="btn-quiet text-left" onClick={() => ask(s)} disabled={busy}>{s}</button>)}</div>
      <div className="mt-6 flex-1 space-y-4" aria-live="polite">
        {msgs.map((m, i) => m.role === "user" ? (
          <p key={i} className="ml-auto max-w-[85%] rounded-lg bg-ink px-4 py-3 text-white">{m.text}</p>
        ) : (
          <div key={i} className="max-w-[92%] rounded-lg border border-rule bg-white p-4">
            {m.error ? <p className="text-short">{m.error}</p> : (<>
              <p className="font-medium">{m.r.answer_simple ?? m.r.answer}</p>
              {m.r.needs_clarification ? null : (<div className="mt-3 space-y-2 text-sm">
                <p className="text-muted">Period: {m.r.period}</p>
                {m.r.calculation?.length > 0 && <details><summary className="cursor-pointer font-medium">How this was calculated</summary><ul className="mt-1 list-disc pl-5 text-muted">{m.r.calculation.map((c) => <li key={c}>{c}</li>)}</ul></details>}
                {m.r.assumptions?.length > 0 && <details><summary className="cursor-pointer font-medium">Assumptions</summary><ul className="mt-1 list-disc pl-5 text-muted">{m.r.assumptions.map((c) => <li key={c}>{c}</li>)}</ul></details>}
                <Badge tone="neutral">{m.r.source === "deterministic" ? "Calculated by the app" : "Calculated by the app, reworded by AI"}</Badge>
              </div>)}
            </>)}
          </div>
        ))}
        {busy && <p className="text-muted">Working it out…</p>}
        <div ref={end} />
      </div>
      <form className="sticky bottom-20 mt-4 flex gap-2 bg-paper py-2 md:bottom-0" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
        <input className="input" aria-label="Your question" placeholder="Ask a question, for example: profit this month" value={q} maxLength={300} onChange={(e) => setQ(e.target.value)} />
        <button className="btn-primary" disabled={busy || q.trim().length < 3}>Ask</button>
      </form>
    </div>
  );
}
