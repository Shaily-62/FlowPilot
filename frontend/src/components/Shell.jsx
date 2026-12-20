import { useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { Icon, Logo, SimStrip } from "./ui";

const NAV = {
  merchant: [["home", "Home", "home"], ["cashflow", "Cash flow", "cashflow"], ["settlements", "Settlements", "settlements"], ["insights", "Insights", "insights"], ["upload", "Upload files", "upload"], ["assistant", "Ask", "assistant"], ["wallet", "Wallet", "wallet"]],
  gig: [["home", "Home", "home"], ["insights", "Insights", "insights"], ["upload", "Upload files", "upload"], ["assistant", "Ask", "assistant"], ["wallet", "Wallet", "wallet"]],
  partner: [["console", "Impact console", "console"]],
};
const PRODUCT = { merchant: "MerchantBrain and FlowPilot", gig: "GigSaathi", partner: "Partner console" };
const TABS = { merchant: ["home", "cashflow", "settlements", "assistant"], gig: ["home", "insights", "upload", "assistant", "wallet"], partner: ["console"] };

export default function Shell() {
  const { me, logout } = useAuth();
  const nav = useNavigate();
  const loc = useLocation();
  const [more, setMore] = useState(false);
  const items = NAV[me.role] ?? [];
  const tabs = items.filter(([to]) => TABS[me.role].includes(to));
  const rest = items.filter(([to]) => !TABS[me.role].includes(to));
  const out = () => { logout(); nav("/"); };
  const side = ({ isActive }) => `flex min-h-[44px] items-center gap-3 rounded-lg px-3 py-2.5 text-[15px] font-medium ${isActive ? "bg-white text-brand" : "text-white/90 hover:bg-white/10"}`;
  const tab = ({ isActive }) => `flex min-h-[56px] flex-1 flex-col items-center justify-center gap-0.5 px-1 text-xs font-medium ${isActive ? "text-brand" : "text-muted"}`;
  const moreActive = rest.some(([to]) => loc.pathname.endsWith(`/${to}`));

  return (
    <div className="min-h-screen">
      <SimStrip />
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-white focus:p-3">Skip to content</a>
      <header className="flex items-center justify-between bg-brand px-4 py-3 md:hidden"><Logo light /><button className="rounded-lg border border-white/40 px-3 py-2 text-sm font-medium text-white min-h-[44px]" onClick={out}>Sign out</button></header>
      <div className="mx-auto flex max-w-[88rem]">
        <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col bg-brand p-5 md:flex" aria-label="Main navigation">
          <Logo light />
          <p className="mt-1 text-sm text-white/70">{PRODUCT[me.role]}</p>
          <nav className="mt-8 flex flex-col gap-1">{items.map(([to, label, icon]) => <NavLink key={to} to={`/app/${to}`} className={side}><Icon name={icon} />{label}</NavLink>)}</nav>
          <div className="mt-auto border-t border-white/20 pt-4 text-sm text-white">
            <p className="font-medium">{me.name}</p>
            <p className="text-white/70">{me.is_demo ? "Demo account" : me.role}</p>
            <button className="btn mt-3 w-full border border-white/40 text-white hover:bg-white/10" onClick={out}>Sign out</button>
          </div>
        </aside>
        <main id="main" className="min-w-0 flex-1 px-4 pb-28 pt-6 sm:px-8 md:pb-12"><Outlet /></main>
      </div>

      <nav aria-label="Main navigation" className="fixed inset-x-0 bottom-0 z-40 flex border-t border-rule bg-white pb-[env(safe-area-inset-bottom)] md:hidden">
        {tabs.map(([to, label, icon]) => <NavLink key={to} to={`/app/${to}`} className={tab}><Icon name={icon} />{label}</NavLink>)}
        {rest.length > 0 && <button className={`flex min-h-[56px] flex-1 flex-col items-center justify-center gap-0.5 text-xs font-medium ${moreActive ? "text-brand" : "text-muted"}`} aria-expanded={more} onClick={() => setMore((v) => !v)}><Icon name="more" />More</button>}
      </nav>
      {more && (
        <div className="fixed inset-0 z-50 md:hidden" onMouseDown={(e) => e.target === e.currentTarget && setMore(false)}>
          <div className="absolute inset-x-0 bottom-0 rounded-t-2xl bg-white p-4 pb-24 shadow-xl" role="dialog" aria-label="More pages">
            {rest.map(([to, label, icon]) => <NavLink key={to} to={`/app/${to}`} onClick={() => setMore(false)} className="flex min-h-[48px] items-center gap-3 rounded-lg px-3 text-base font-medium text-brand hover:bg-cyan-soft"><Icon name={icon} />{label}</NavLink>)}
          </div>
        </div>
      )}
    </div>
  );
}
