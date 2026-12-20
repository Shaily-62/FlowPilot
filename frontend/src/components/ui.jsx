import { useEffect, useId, useRef } from "react";
import { Link } from "react-router-dom";

export function Logo({ light = false }) {
  return <span className={`font-display text-xl font-bold ${light ? "text-white" : "text-brand"}`}>Paytm <span className={light ? "text-cyan" : "text-cyan-deep"}>FlowPilot</span></span>;
}

const ICONS = {
  home: "M3 11l9-8 9 8v10a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  cashflow: "M3 17l6-6 4 4 8-8M15 7h6v6",
  settlements: "M9 11l3 3L22 4M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11",
  insights: "M12 3a6 6 0 0 0-4 10.5V17h8v-3.5A6 6 0 0 0 12 3zM9 21h6",
  upload: "M12 16V4m0 0l-4 4m4-4l4 4M4 20h16",
  assistant: "M21 15a2 2 0 0 1-2 2H8l-5 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z",
  wallet: "M3 7a2 2 0 0 1 2-2h14v4M3 7v10a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-8H5a2 2 0 0 1-2-2zM16 14h2",
  console: "M4 20V10m6 10V4m6 16v-7m4 7H2",
  more: "M5 12h.01M12 12h.01M19 12h.01",
};
export function Icon({ name, className = "h-5 w-5" }) {
  return <svg aria-hidden viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className={className}><path d={ICONS[name] ?? ICONS.home} /></svg>;
}

/** Where a recommendation's suggested action leads inside the app. */
export function recommendationLink(rec) {
  const t = rec?.suggested_action?.type;
  return ({ review_settlement: ["/app/settlements", "Open settlements"], check_statement: ["/app/upload", "Upload a statement"], review_payout_plan: ["/app/cashflow", "Open payment plan"],
    review_wallet_allocation: ["/app/wallet", "Review in wallet"], review_anomaly: ["/app/insights", "Review"] })[t] ?? null;
}

export function SimStrip() {
  return (
    <div role="note" className="bg-sim-soft text-sim text-sm font-medium px-4 py-2 text-center border-b border-sim/30">
      Demo with synthetic data and a simulated wallet. No real money moves.
    </div>
  );
}

export function SimBadge({ children = "Simulated" }) {
  return <span className="inline-flex items-center rounded border border-sim/50 bg-sim-soft px-2 py-0.5 text-xs font-semibold text-sim">{children}</span>;
}

const TONES = { ok: "bg-ok-soft text-ok", short: "bg-short-soft text-short", warn: "bg-sim-soft text-sim", info: "bg-action-soft text-action-dark", neutral: "bg-rule/60 text-ink" };
export function Badge({ tone = "neutral", children }) {
  return <span className={`inline-flex items-center rounded px-2 py-0.5 text-xs font-semibold ${TONES[tone]}`}>{children}</span>;
}

export function Spinner({ label = "Loading" }) {
  return <div role="status" className="flex items-center gap-3 p-6 text-muted"><span className="h-5 w-5 animate-spin rounded-full border-2 border-rule border-t-action" aria-hidden /> {label}…</div>;
}

export function ErrorBox({ error, onRetry }) {
  if (!error) return null;
  return (
    <div role="alert" className="rounded-md border border-short/40 bg-short-soft p-4 text-short">
      <p className="font-semibold">Something went wrong</p>
      <p className="mt-1 text-sm">{error.message}</p>
      {onRetry && <button className="btn-quiet mt-3" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export function Empty({ title, children, action }) {
  return (
    <div className="rounded-md border border-dashed border-rule bg-white p-8 text-center">
      <p className="font-display text-lg font-semibold">{title}</p>
      <p className="mx-auto mt-1 max-w-md text-muted">{children}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function Banner({ tone = "warn", title, children }) {
  const cls = { warn: "border-sim/40 bg-sim-soft text-ink", short: "border-short/40 bg-short-soft text-ink", ok: "border-ok/40 bg-ok-soft text-ink", info: "border-action/40 bg-action-soft text-ink" }[tone];
  return (
    <div role={tone === "short" ? "alert" : "status"} className={`rounded-md border p-4 ${cls}`}>
      {title && <p className="font-semibold">{title}</p>}
      <div className={title ? "mt-1 text-sm" : ""}>{children}</div>
    </div>
  );
}

export function Section({ title, hint, right, children }) {
  return (
    <section className="mt-8">
      <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
        <div><h2 className="text-xl font-bold">{title}</h2>{hint && <p className="text-sm text-muted">{hint}</p>}</div>
        {right}
      </div>
      {children}
    </section>
  );
}

/** One figure with its label, period and source (every metric states all three). */
export function Figure({ label, value, period, source, tone }) {
  const color = tone === "short" ? "text-short" : tone === "ok" ? "text-ok" : "text-ink";
  return (
    <div className="border-l-4 border-cyan pl-3">
      <p className="text-sm font-medium text-muted">{label}</p>
      <p className={`font-display text-3xl font-bold ${color}`}>{value}</p>
      <p className="text-xs text-muted">{period}{source ? `. Source: ${source}` : ""}</p>
    </div>
  );
}

export function Field({ label, hint, error, children }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="label">{label}</label>
      {children(id)}
      {hint && !error && <p className="hint">{hint}</p>}
      {error && <p role="alert" className="mt-1 text-sm font-medium text-short">{error}</p>}
    </div>
  );
}

export function Modal({ title, onClose, children, labelledBy }) {
  const ref = useRef(null);
  useEffect(() => {
    const prev = document.activeElement;
    ref.current?.focus();
    const onKey = (e) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); prev?.focus?.(); };
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-ink/50 p-0 sm:items-center sm:p-4" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby={labelledBy ?? "modal-title"} className="max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-t-xl bg-white p-6 shadow-xl sm:rounded-xl">
        <h2 id={labelledBy ?? "modal-title"} className="text-xl font-bold">{title}</h2>
        {children}
      </div>
    </div>
  );
}

export function PageTitle({ title, sub }) {
  return <header><h1 className="text-3xl font-bold sm:text-4xl">{title}</h1>{sub && <p className="mt-1 text-muted">{sub}</p>}</header>;
}

export const LinkButton = ({ to, children, quiet }) => <Link to={to} className={quiet ? "btn-quiet" : "btn-primary"}>{children}</Link>;
