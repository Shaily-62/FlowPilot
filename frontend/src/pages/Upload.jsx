import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, notifyDataChanged, uploadPreview } from "../lib/api";
import JourneyBar from "../components/JourneyBar";
import { useApi } from "../lib/useApi";
import { Badge, Banner, ErrorBox, Field, PageTitle, Section, Spinner } from "../components/ui";

const MAX_MB = 5;
// where to go after each kind of import
const NEXT = {
  sales: [["/app/home", "See your dashboard", true], ["/app/cashflow", "Check cash flow"]],
  settlements: [["/app/settlements", "Compare with sales", true]],
  expenses: [["/app/insights", "Check unusual expenses", true], ["/app/home", "See your dashboard"]],
  earnings: [["/app/home", "See earnings and your plan", true]],
  personal_expenses: [["/app/home", "See your spending", true]],
  payouts: [["/app/home", "See your dashboard", true]],
};
const SKIP = new Set(["row_key", "source_ref", "flags", "row_number", "batch_id"]);
const cols = (rows) => (rows[0] ? Object.keys(rows[0]).filter((k) => !SKIP.has(k)).slice(0, 7) : []);
const cell = (v) => (Array.isArray(v) ? v.join(", ") : v === null || v === undefined ? "" : String(v));

export default function Upload() {
  const types = useApi("/api/document-types");
  const history = useApi("/api/uploads/history");
  const [file, setFile] = useState(null);
  const [docType, setDocType] = useState("");
  const [progress, setProgress] = useState(null);
  const [preview, setPreview] = useState(null);
  const [mapping, setMapping] = useState({});
  const [includeRepeats, setIncludeRepeats] = useState(false);
  const [error, setError] = useState(null);
  const [saved, setSaved] = useState(null);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const input = useRef(null);

  function pick(f) {
    setError(null); setSaved(null); setPreview(null);
    if (!f) return;
    if (!/\.(csv|xlsx|pdf)$/i.test(f.name)) return setError(new Error("Choose a CSV, XLSX or text-based PDF file."));
    if (f.size > MAX_MB * 1024 * 1024) return setError(new Error(`That file is larger than ${MAX_MB} MB. Split it and upload in parts.`));
    setFile(f);
  }

  async function runPreview(m) {
    setBusy(true); setError(null); setProgress(0);
    try {
      const p = await uploadPreview(file, { docType: docType || preview?.doc_type, mapping: m, onProgress: setProgress });
      setPreview(p); setMapping(p.mapping); setDocType(p.doc_type);
    } catch (e) { setError(e); setPreview(null); } finally { setBusy(false); setProgress(null); }
  }

  async function confirm() {
    setBusy(true); setError(null);
    try {
      const r = await api(`/api/uploads/${preview.batch_id}/confirm`, { method: "POST", body: { confirmed: true, include_repeated_in_file: includeRepeats } });
      setSaved(r); setPreview(null); setFile(null); history.reload(); notifyDataChanged();
    } catch (e) { setError(e); } finally { setBusy(false); }
  }

  const repeated = preview?.duplicates.filter((d) => d.reason === "repeated in this file" && d.kind === "possible").length ?? 0;
  return (
    <div>
      <PageTitle title="Upload files" sub="Add sales, settlements, expenses or earnings. You review everything before anything is saved. Files never trigger payments." />

      <JourneyBar />
      {saved && (
        <div className="mt-6"><Banner tone="ok" title="Import saved">{saved.rows_imported} rows from {saved.file_name} were saved. {saved.rows_rejected > 0 && `${saved.rows_rejected} rows were rejected.`}
          <div className="mt-3 flex flex-wrap gap-2">
            {NEXT[saved.doc_type]?.map(([to, label, primary]) => <Link key={to + label} to={to} className={primary ? "btn-primary" : "btn-quiet"}>{label}</Link>)}
            <button className="btn-quiet" onClick={() => setSaved(null)}>Add another file</button>
          </div></Banner></div>
      )}

      {!preview && (
        <div className="mt-6 grid gap-4">
          <Field label="Document type" hint="Leave on automatic and we will suggest one from the column names.">
            {(id) => (
              <select id={id} className="input max-w-sm" value={docType} onChange={(e) => setDocType(e.target.value)}>
                <option value="">Detect automatically</option>
                {types.data?.map((t) => <option key={t.doc_type} value={t.doc_type}>{t.label}</option>)}
              </select>
            )}
          </Field>
          <div
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files?.[0]); }}
            className={`rounded-md border-2 border-dashed p-8 text-center ${drag ? "border-action bg-action-soft" : "border-rule bg-white"}`}
          >
            <p className="font-display text-lg font-semibold">{file ? file.name : "Drag a file here"}</p>
            <p className="mt-1 text-sm text-muted">CSV, XLSX or text PDF, up to {MAX_MB} MB.</p>
            <input ref={input} type="file" accept=".csv,.xlsx,.pdf" className="sr-only" aria-label="Choose a file" onChange={(e) => pick(e.target.files?.[0])} />
            <div className="mt-4 flex flex-wrap justify-center gap-3">
              <button type="button" className="btn-quiet" onClick={() => input.current?.click()}>Choose a file</button>
              <button type="button" className="btn-primary" disabled={!file || busy} onClick={() => runPreview(undefined)}>{busy ? "Checking…" : "Check this file"}</button>
            </div>
            {progress !== null && <div className="mx-auto mt-4 h-2 max-w-sm overflow-hidden rounded bg-rule" role="progressbar" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} aria-label="Upload progress"><div className="h-full bg-action" style={{ width: `${progress}%` }} /></div>}
          </div>
          <details className="text-sm"><summary className="cursor-pointer font-medium">Download CSV templates</summary>
            <ul className="mt-2 grid gap-1 sm:grid-cols-2">{types.data?.map((t) => <li key={t.doc_type}><a className="text-action-dark underline" href={`/api/templates/${t.doc_type}.csv`}>{t.label} template</a></li>)}</ul>
          </details>
        </div>
      )}
      <div className="mt-4"><ErrorBox error={error} /></div>

      {preview && (
        <div className="mt-6">
          <Banner tone="info" title={`Review: ${types.data?.find((t) => t.doc_type === preview.doc_type)?.label ?? preview.doc_type}`}>
            {preview.summary.accepted} ready to save, {preview.summary.rejected} rejected, {preview.summary.duplicates} already imported or repeated. Nothing is saved until you confirm.
          </Banner>
          {preview.warnings.map((w) => <p key={w} className="mt-2 text-sm text-sim">{w}</p>)}

          <Section title="Column mapping" hint="Check each field points to the right column. Required fields must be mapped.">
            <div className="grid gap-3 sm:grid-cols-2">
              {Object.keys(preview.mapping).map((field) => (
                <Field key={field} label={field.replaceAll("_", " ")}>
                  {(id) => <select id={id} className="input" value={mapping[field] ?? ""} onChange={(e) => setMapping({ ...mapping, [field]: e.target.value || null })}><option value="">Not in file</option>{preview.columns.map((c) => <option key={c} value={c}>{c}</option>)}</select>}
                </Field>
              ))}
            </div>
            <button className="btn-quiet mt-3" disabled={busy} onClick={() => runPreview(mapping)}>Update preview</button>
          </Section>

          <Section title="Rows ready to save" hint={`Showing the first ${preview.accepted_sample.length}.`}>
            <div className="overflow-x-auto border-t border-rule bg-white">
              <table className="w-full text-sm">
                <thead><tr>{cols(preview.accepted_sample).map((c) => <th key={c} className="border-b border-rule px-3 py-2 text-left font-semibold">{c.replaceAll("_", " ")}</th>)}<th className="border-b border-rule px-3 py-2 text-left">Notes</th></tr></thead>
                <tbody>{preview.accepted_sample.map((r) => (
                  <tr key={r.row_number}>{cols(preview.accepted_sample).map((c) => <td key={c} className="border-b border-rule px-3 py-2">{cell(r[c])}</td>)}
                    <td className="border-b border-rule px-3 py-2">{r.flags.length ? <Badge tone="warn">{r.flags[0]}</Badge> : null}</td></tr>))}
                </tbody>
              </table>
            </div>
          </Section>

          {preview.rejected.length > 0 && (
            <Section title={`Rejected rows (${preview.summary.rejected})`} hint="These will not be saved. Fix them in your file and upload again.">
              <ul className="ledger">{preview.rejected.map((r) => <li key={r.row_number} data-tone="short" className="ledger-row grid-cols-[auto_1fr]"><span className="font-semibold">Row {r.row_number}</span><span>{r.reasons.join("; ")}</span></li>)}</ul>
            </Section>
          )}
          {preview.duplicates.length > 0 && (
            <Section title={`Skipped duplicates (${preview.summary.duplicates})`}>
              <ul className="ledger">{preview.duplicates.slice(0, 20).map((d) => <li key={d.row_number} data-tone="warn" className="ledger-row grid-cols-[auto_1fr]"><span className="font-semibold">Row {d.row_number}</span><span>{d.kind === "exact_id" ? "Same ID" : "Possible duplicate"}: {d.reason}</span></li>)}</ul>
              {repeated > 0 && <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={includeRepeats} onChange={(e) => setIncludeRepeats(e.target.checked)} /> Also save the {repeated} repeated row(s) that have no ID (they may be genuine repeats)</label>}
            </Section>
          )}
          <div className="mt-8 flex flex-wrap gap-3">
            <button className="btn-primary" disabled={busy || !preview.summary.can_import} onClick={confirm}>{busy ? "Saving…" : `Save ${preview.summary.accepted} rows`}</button>
            <button className="btn-quiet" onClick={() => { setPreview(null); setFile(null); }}>Cancel</button>
          </div>
        </div>
      )}

      <Section title="Import history">
        {history.loading ? <Spinner /> : history.data?.length ? (
          <ul className="ledger">{history.data.map((h) => <li key={h.batch_id} className="ledger-row grid-cols-[1fr_auto]"><span><span className="font-semibold">{h.file_name}</span> <span className="text-muted">({h.doc_type})</span></span><span className="text-sm text-muted">{h.rows_imported} saved, {h.rows_rejected} rejected</span></li>)}</ul>
        ) : <p className="text-muted">No imports yet.</p>}
      </Section>
    </div>
  );
}
