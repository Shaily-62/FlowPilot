import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Banner, ErrorBox, Field, Logo, SimStrip, Spinner } from "../components/ui";

const PERSONAS = [["merchant", "Shop or small business"], ["gig", "Gig worker or personal finance"]];

export default function Login() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "signup" ? "signup" : "open";
  const [persona, setPersona] = useState("merchant");
  const [accounts, setAccounts] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [token, setToken] = useState("");
  const [name, setName] = useState("");

  useEffect(() => { api("/api/demo-accounts").then(setAccounts).catch((e) => { setAccounts([]); setError(e); }); }, []);

  async function go(t) {
    setBusy(true); setError(null);
    try { const me = await login(t); nav(me.role === "partner" ? "/app/console" : me.onboarded ? "/app/home" : "/onboarding"); }
    catch (e) { setError(e); } finally { setBusy(false); }
  }
  async function signup(e) {
    e.preventDefault();
    if (name.trim().length < 2) return setError(new Error("Enter your name (at least 2 characters)."));
    setBusy(true); setError(null);
    try { const r = await api("/api/demo/register", { method: "POST", body: { role: persona, name: name.trim() } }); await go(r.token); }
    catch (err) { setError(err); setBusy(false); }
  }

  const shown = accounts?.filter((a) => a.role === persona) ?? [];
  const partner = accounts?.find((a) => a.role === "partner");
  const tabBtn = (id, label) => <button role="tab" aria-selected={tab === id} className={`min-h-[44px] flex-1 rounded-lg px-3 text-sm font-semibold ${tab === id ? "bg-brand text-white" : "text-brand"}`} onClick={() => setParams(id === "signup" ? { tab: "signup" } : {})}>{label}</button>;

  return (
    <div className="min-h-screen">
      <SimStrip />
      <main className="mx-auto max-w-xl px-5 py-8">
        <div className="flex items-center justify-between"><Link to="/"><Logo /></Link><Link to="/" className="text-sm text-action-dark underline">Back to start</Link></div>
        <h1 className="mt-6 text-3xl font-bold">Get started</h1>
        <p className="mt-1 text-muted">This is a demo. Accounts hold synthetic data and a simulated wallet. Real sign-up needs Supabase Auth, which is not configured in this prototype.</p>

        <div role="tablist" aria-label="Choose how to start" className="mt-6 flex gap-1 rounded-xl bg-white p-1 border border-rule">{tabBtn("open", "Use a ready demo")}{tabBtn("signup", "Create a demo workspace")}</div>

        <fieldset className="mt-6">
          <legend className="label">I am a</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {PERSONAS.map(([v, label]) => (
              <label key={v} className={`flex min-h-[44px] cursor-pointer items-center gap-3 rounded-lg border p-3 ${persona === v ? "border-cyan bg-cyan-soft" : "border-rule bg-white"}`}>
                <input type="radio" name="persona" checked={persona === v} onChange={() => setPersona(v)} /> {label}
              </label>
            ))}
          </div>
        </fieldset>

        {tab === "open" ? (
          <div className="mt-6" aria-live="polite">
            {accounts === null && <Spinner />}
            {shown.map((a) => (
              <div key={a.token} className="panel flex items-center justify-between gap-3">
                <div><p className="font-semibold">{a.name}</p><p className="text-sm text-muted">Preloaded with synthetic data. Simulated wallet.</p></div>
                <button className="btn-primary" disabled={busy} onClick={() => go(a.token)}>Open</button>
              </div>
            ))}
            {accounts && shown.length === 0 && !error && <Banner tone="info">No demo account for this type. Demo mode may be off.</Banner>}
          </div>
        ) : (
          <form onSubmit={signup} className="mt-6 grid gap-4" noValidate>
            <Field label="Your name" hint="Shown only in this demo. No password, email or phone number is collected.">{(id) => <input id={id} className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={60} autoComplete="name" />}</Field>
            <p className="text-sm text-muted">You start with an empty workspace, answer a few questions, then upload files or load synthetic sample data.</p>
            <button className="btn-primary" disabled={busy}>{busy ? "Creating…" : "Create demo workspace"}</button>
          </form>
        )}
        {error && <div className="mt-4"><ErrorBox error={error} /></div>}

        {partner && <p className="mt-6 text-sm">Paytm partner? <button className="font-medium text-action-dark underline" onClick={() => go(partner.token)}>Open the demo impact console</button></p>}
        <details className="mt-8 text-sm">
          <summary className="cursor-pointer font-medium">I have an access token</summary>
          <div className="mt-3 flex gap-2">
            <input className="input" aria-label="Access token" value={token} onChange={(e) => setToken(e.target.value)} placeholder="Paste a Supabase access token" />
            <button className="btn-quiet" disabled={!token || busy} onClick={() => go(token.trim())}>Use token</button>
          </div>
        </details>
      </main>
    </div>
  );
}
