import { Link } from "react-router-dom";
import { Logo, SimStrip } from "../components/ui";
import { inr } from "../lib/format";

const EXAMPLE = [
  ["Sales you recorded", 50000, null],
  ["Fee on the statement", -500, null],
  ["Expected in your account", 49500, "ok"],
  ["Received", 47500, null],
  ["Difference to check", -2000, "short"],
];

const STEPS = [
  ["Tell us about you", "A few plain questions about your shop or your work."],
  [
    "Add your records",
    "Upload sales, settlements, expenses or earnings, or try synthetic sample data.",
  ],
  [
    "See what stands out",
    "Mismatched settlements, cash-flow dips, safe savings, each with the evidence.",
  ],
  [
    "Take a wallet step",
    "Review it, confirm it, and see it in a simulated wallet ledger.",
  ],
];

export default function Landing() {
  return (
    <div className="min-h-screen bg-white">
      <SimStrip />
      <div className="bg-brand text-white">
        <header className="mx-auto flex max-w-6xl items-center justify-between px-5 py-4">
          <Logo light />
          <nav className="flex gap-2" aria-label="Start">
            <Link
              to="/login"
              className="btn border border-white/40 text-white hover:bg-white/10"
            >
              Open demo
            </Link>
          </nav>
        </header>
        <div className="mx-auto grid max-w-6xl gap-10 px-5 pb-14 pt-8 md:grid-cols-2 md:items-center">
          <div>
            <h1 className="text-4xl font-bold leading-tight !text-white sm:text-5xl">
              See what the money did, and what is safe to do next.
            </h1>
            <p className="mt-4 max-w-prose text-lg text-white/85">
              For shop owners and gig workers. Upload your records and FlowPilot
              checks settlements, plans payments around your cash balance, and
              shows how much you can save without touching essentials.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link to="/login" className="btn-cyan">
                Try a demo account
              </Link>
              <Link
                to="/login?tab=signup"
                className="btn border border-white/40 text-white hover:bg-white/10"
              >
                Create a demo workspace
              </Link>
            </div>
          </div>
          <figure
            aria-label="Example reconciliation"
            className="rounded-xl bg-white p-1 text-ink shadow-lg"
          >
            <div className="ledger !rounded-lg !border-0">
              <p className="border-b border-rule px-4 py-2 text-sm font-semibold text-muted">
                Example: one day of card and UPI sales
              </p>
              {EXAMPLE.map(([label, v, tone]) => (
                <div
                  key={label}
                  data-tone={tone ?? undefined}
                  className="ledger-row grid-cols-[1fr_auto]"
                >
                  <span className={tone === "short" ? "font-semibold" : ""}>
                    {label}
                  </span>
                  <span
                    className={`num font-semibold ${tone === "short" ? "text-short" : ""}`}
                  >
                    {inr(v)}
                  </span>
                </div>
              ))}
            </div>
            <figcaption className="px-3 py-2 text-sm text-muted">
              Sample numbers. FlowPilot shows the evidence behind a gap. It does
              not decide whether it is a loss or an error.
            </figcaption>
          </figure>
        </div>
      </div>

      <section className="mx-auto max-w-6xl px-5 py-12" aria-labelledby="how">
        <h2 id="how" className="text-2xl font-bold">
          How it works
        </h2>
        <ol className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {STEPS.map(([t, d], i) => (
            <li key={t} className="panel">
              <span
                className="flex h-7 w-7 items-center justify-center rounded-full bg-brand text-sm font-bold text-white"
                aria-hidden
              >
                {i + 1}
              </span>
              <p className="mt-3 font-display text-lg font-bold text-brand">
                {t}
              </p>
              <p className="mt-1 text-sm text-muted">{d}</p>
            </li>
          ))}
        </ol>
      </section>

      <section className="border-t border-rule bg-paper">
        <div className="mx-auto grid max-w-6xl gap-8 px-5 py-12 md:grid-cols-3">
          <div>
            <h2 className="text-xl font-bold">For shop owners</h2>
            <p className="mt-2 text-muted">
              Match sales to settlements, spot missing or short payouts,
              forecast sales, and see which supplier or rent payment fits your
              balance and on which day.
            </p>
          </div>
          <div>
            <h2 className="text-xl font-bold">For gig workers</h2>
            <p className="mt-2 text-muted">
              See weekly earnings and how much they swing. Get a savings plan
              that pays essentials and an emergency reserve first. If income
              drops, the plan shrinks instead of forcing a fixed amount.
            </p>
          </div>
          <div>
            <h2 className="text-xl font-bold">A wallet step you control</h2>
            <p className="mt-2 text-muted">
              Every wallet action shows amount, source and destination, then
              waits for your confirmation. In this prototype the wallet is a
              simulated ledger, so nothing real is paid.
            </p>
          </div>
        </div>
      </section>
      <footer className="mx-auto max-w-6xl px-5 py-8 text-sm text-muted">
        FlowPilot@2026
      </footer>
    </div>
  );
}
