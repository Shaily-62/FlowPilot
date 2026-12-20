import { useState } from "react";
import { inr } from "../lib/format";
import { Badge, Modal, SimBadge } from "./ui";

/** Confirmation screen for a SIMULATED wallet action. Nothing happens until the user ticks the box and confirms. */
export default function ReviewDialog({ proposal, onConfirm, onCancel, busy = false, result = null, footer = null }) {
  const [understood, setUnderstood] = useState(false);
  const rows = [
    ["Amount", inr(proposal.amount)],
    ["Fee", proposal.fee ? inr(proposal.fee) : "None"],
    ["Total taken from source", inr(proposal.total_debit)],
    ["Purpose", proposal.purpose],
    ["From", proposal.source],
    ["To", proposal.destination],
    ["Balance in source now", inr(proposal.source_balance)],
  ];

  if (result) {
    const ok = result.status === "success";
    return (
      <Modal title={ok ? "Done in the demo wallet" : "The demo action did not complete"} onClose={onCancel}>
        <div className="mt-3 flex items-center gap-2"><Badge tone={ok ? "ok" : "short"}>{result.status}</Badge><SimBadge /></div>
        <p className="mt-3">{ok ? `${inr(result.amount)} was moved in the simulated ledger. Reference ${result.reference}.` : result.failure_reason}</p>
        <p className="mt-2 text-sm text-muted">Simulated. No real money moved and no Paytm account was touched.{result.replayed ? " This confirmation was already processed, so it was not applied twice." : ""}</p>
        <div className="mt-5 flex flex-wrap gap-3">{ok && footer}<button className={ok && footer ? "btn-quiet" : "btn-primary"} onClick={onCancel}>Close</button></div>
      </Modal>
    );
  }

  const blocked = !proposal.sufficient_funds;
  return (
    <Modal title="Review before you confirm" onClose={onCancel}>
      <p className="mt-2"><SimBadge>Simulated action</SimBadge></p>
      <dl className="mt-4 divide-y divide-rule border-y border-rule text-sm">
        {rows.map(([k, v]) => <div key={k} className="grid grid-cols-[10rem_1fr] gap-2 py-2"><dt className="text-muted">{k}</dt><dd className="font-medium">{v}</dd></div>)}
      </dl>
      {blocked && <p role="alert" className="mt-3 rounded-md bg-short-soft p-3 text-sm text-short">The source balance is lower than the total. You cannot confirm this action.</p>}
      <p className="mt-3 text-sm text-muted">{proposal.notice}</p>
      <label className="mt-4 flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={understood} onChange={(e) => setUnderstood(e.target.checked)} />
        <span>I understand this changes a demo ledger only. It is not a real payment.</span></label>
      <div className="mt-5 flex flex-wrap gap-3">
        <button className="btn-primary" disabled={blocked || !understood || busy} onClick={onConfirm}>{busy ? "Working…" : "Confirm simulated action"}</button>
        <button className="btn-quiet" onClick={onCancel} disabled={busy}>Cancel</button>
      </div>
    </Modal>
  );
}
