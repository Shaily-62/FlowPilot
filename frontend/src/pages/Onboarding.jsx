import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { ErrorBox, Field, Logo, PageTitle, SimStrip, Spinner } from "../components/ui";

const CATS = [["grocery", "Grocery"], ["retail", "Retail"], ["restaurant", "Restaurant"], ["tailoring", "Tailoring"], ["services", "Services"], ["other", "Other"]];
const WORK = [["delivery", "Delivery"], ["ride_hailing", "Ride-hailing"], ["freelance", "Freelance"], ["domestic_services", "Domestic services"], ["other", "Other"]];
const num = (v) => (v === "" || v === null ? null : Number(v));

export default function Onboarding() {
  const { me, loading, refresh } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ language: "en", reserve_months: 3 });
  const [errs, setErrs] = useState({});
  const [apiErr, setApiErr] = useState(null);
  const [busy, setBusy] = useState(false);

  if (loading) return <Spinner />;
  if (!me) return <Navigate to="/login" replace />;
  if (me.role === "partner" || me.onboarded) return <Navigate to="/app" replace />;
  const set = (k) => (e) => setF((s) => ({ ...s, [k]: e.target.value }));
  const merchant = me.role === "merchant";

  function validate() {
    const e = {};
    if (merchant) {
      if (!f.business_name?.trim()) e.business_name = "Enter your business name.";
      if (!f.category) e.category = "Choose a category.";
      if (f.approx_monthly_sales !== undefined && f.approx_monthly_sales !== "" && Number(f.approx_monthly_sales) < 0) e.approx_monthly_sales = "Use zero or more.";
    } else {
      if (f.essentials === undefined || f.essentials === "" || Number(f.essentials) < 0) e.essentials = "Enter your monthly essential expenses (zero or more).";
      if (f.goal_target && Number(f.goal_target) <= 0) e.goal_target = "The goal amount must be more than zero.";
      if (f.goal_target && !f.goal_date) e.goal_date = "Choose a target date, or clear the goal amount.";
      if (f.goal_date && new Date(f.goal_date) <= new Date()) e.goal_date = "Choose a date in the future.";
    }
    setErrs(e);
    return Object.keys(e).length === 0;
  }

  async function submit(ev) {
    ev.preventDefault();
    if (!validate()) return;
    setBusy(true); setApiErr(null);
    try {
      if (merchant) {
        await api("/api/onboarding/merchant", { method: "POST", body: { business_name: f.business_name.trim(), category: f.category, size: f.size || null, approx_monthly_sales: num(f.approx_monthly_sales), safety_buffer: num(f.safety_buffer), language: f.language } });
      } else {
        await api("/api/onboarding/gig", { method: "POST", body: { name: f.name || null, work_category: f.work_category || "other", platform: f.platform || null, monthly_income: num(f.monthly_income), essentials: Number(f.essentials), existing_savings: Number(f.existing_savings || 0), reserve_months: Number(f.reserve_months), language: f.language,
          goal: f.goal_target ? { name: f.goal_name || "My goal", target: Number(f.goal_target), saved: Number(f.goal_saved || 0), target_date: f.goal_date } : null } });
      }
      await refresh(); nav("/app/upload");
    } catch (e) { setApiErr(e); } finally { setBusy(false); }
  }

  return (
    <div className="min-h-screen">
      <SimStrip />
      <main className="mx-auto max-w-2xl px-5 py-8">
        <Logo />
        <p className="mt-4 text-sm font-medium text-muted">Step 1 of 4: your profile</p>
        <PageTitle title={merchant ? "Tell us about your business" : "Tell us about your work and money"} sub="Plain numbers are fine. You can change them later." />
        <form onSubmit={submit} noValidate className="mt-6 grid gap-5">
          {merchant ? (<>
            <Field label="Business name" error={errs.business_name}>{(id) => <input id={id} className="input" value={f.business_name ?? ""} onChange={set("business_name")} />}</Field>
            <Field label="Category" error={errs.category}>{(id) => <select id={id} className="input" value={f.category ?? ""} onChange={set("category")}><option value="">Choose…</option>{CATS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>}</Field>
            <Field label="Business size">{(id) => <select id={id} className="input" value={f.size ?? ""} onChange={set("size")}><option value="">Not sure</option><option value="micro">Micro (just me or one helper)</option><option value="small">Small</option><option value="medium">Medium</option></select>}</Field>
            <Field label="Approximate monthly sales (₹)" error={errs.approx_monthly_sales} hint="Optional. Your real numbers replace this once you upload files.">{(id) => <input id={id} inputMode="numeric" type="number" min="0" className="input" value={f.approx_monthly_sales ?? ""} onChange={set("approx_monthly_sales")} />}</Field>
            <Field label="Cash you want to keep as a safety buffer (₹)" hint="FlowPilot warns you before your wallet balance would fall below this.">{(id) => <input id={id} type="number" min="0" className="input" value={f.safety_buffer ?? ""} onChange={set("safety_buffer")} />}</Field>
          </>) : (<>
            <Field label="Your name">{(id) => <input id={id} className="input" value={f.name ?? ""} onChange={set("name")} />}</Field>
            <Field label="Type of work">{(id) => <select id={id} className="input" value={f.work_category ?? ""} onChange={set("work_category")}><option value="">Choose…</option>{WORK.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>}</Field>
            <Field label="Platform or company">{(id) => <input id={id} className="input" value={f.platform ?? ""} onChange={set("platform")} />}</Field>
            <Field label="Typical monthly income (₹)" hint="Optional. Uploaded earnings are used instead once you add them.">{(id) => <input id={id} type="number" min="0" className="input" value={f.monthly_income ?? ""} onChange={set("monthly_income")} />}</Field>
            <Field label="Monthly essential expenses (₹)" error={errs.essentials} hint="Rent, food, transport, bills, loan payments. We never plan savings from this money.">{(id) => <input id={id} type="number" min="0" className="input" value={f.essentials ?? ""} onChange={set("essentials")} />}</Field>
            <Field label="Savings you already have (₹)">{(id) => <input id={id} type="number" min="0" className="input" value={f.existing_savings ?? ""} onChange={set("existing_savings")} />}</Field>
            <Field label="Emergency reserve" hint="How many months of essentials to keep aside first.">{(id) => <select id={id} className="input" value={f.reserve_months} onChange={set("reserve_months")}>{[1, 2, 3, 6].map((m) => <option key={m} value={m}>{m} month{m > 1 ? "s" : ""}</option>)}</select>}</Field>
            <fieldset className="grid gap-4 rounded-md border border-rule bg-white p-4">
              <legend className="px-1 text-sm font-semibold">A goal to save for (optional)</legend>
              <Field label="Goal name">{(id) => <input id={id} className="input" placeholder="Laptop, bike…" value={f.goal_name ?? ""} onChange={set("goal_name")} />}</Field>
              <Field label="Target amount (₹)" error={errs.goal_target}>{(id) => <input id={id} type="number" min="0" className="input" value={f.goal_target ?? ""} onChange={set("goal_target")} />}</Field>
              <Field label="Already saved for it (₹)">{(id) => <input id={id} type="number" min="0" className="input" value={f.goal_saved ?? ""} onChange={set("goal_saved")} />}</Field>
              <Field label="Target date" error={errs.goal_date}>{(id) => <input id={id} type="date" className="input" value={f.goal_date ?? ""} onChange={set("goal_date")} />}</Field>
            </fieldset>
          </>)}
          <Field label="Language">{(id) => <select id={id} className="input" value={f.language} onChange={set("language")}><option value="en">English</option><option value="hi">Hindi (labels coming soon)</option></select>}</Field>
          <ErrorBox error={apiErr} />
          <button className="btn-primary" disabled={busy}>{busy ? "Saving…" : "Save and continue"}</button>
        </form>
      </main>
    </div>
  );
}
