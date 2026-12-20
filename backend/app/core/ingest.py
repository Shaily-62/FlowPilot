"""File ingestion: validation, parsing (CSV/XLSX/text PDF), document-type detection,
column mapping, row normalisation, duplicate detection and import preview.
Nothing here writes to a database or moves money. Ambiguous data is rejected or flagged, never guessed."""
from __future__ import annotations
import hashlib, io, os, re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Iterable
import pandas as pd
from .money import parse_amount

MAX_BYTES = 5 * 1024 * 1024
MAX_ROWS = 50_000
MAX_PDF_PAGES = 50
ALLOWED_EXT = (".csv", ".xlsx", ".pdf")


class FileRejected(ValueError):
    """The file cannot be processed (wrong type, too big, corrupt...)."""


class NeedsOCR(FileRejected):
    """Scanned PDF: no text layer. OCR is not configured in this prototype."""


# ---------------------------------------------------------------- document types
DOC_TYPES: dict[str, dict] = {
    "sales": dict(persona="merchant", label="Sales transactions", required=["txn_id", "date", "amount"],
                  optional=["payment_method", "status", "description", "category"], money=["amount"]),
    "settlements": dict(persona="merchant", label="Settlement statement", required=["settlement_date", "net_amount"],
                        optional=["settlement_id", "utr", "gross_amount", "fee", "tax", "status", "txn_ids", "sales_date"],
                        money=["gross_amount", "fee", "tax", "net_amount"]),
    "expenses": dict(persona="merchant", label="Business expenses", required=["date", "amount"],
                     optional=["category", "description", "payee", "payment_method"], money=["amount"]),
    "earnings": dict(persona="gig", label="Daily earnings", required=["date", "gross_amount"],
                     optional=["platform", "incentive", "deduction", "net_amount", "trips", "hours"],
                     money=["gross_amount", "incentive", "deduction", "net_amount"]),
    "payouts": dict(persona="both", label="Payout statement", required=["payout_date", "amount"],
                    optional=["utr", "platform", "status"], money=["amount"]),
    "personal_expenses": dict(persona="gig", label="Personal expenses", required=["date", "amount"],
                              optional=["category", "description", "payee"], money=["amount"]),
}

ALIASES: dict[str, list[str]] = {
    "txn_id": ["transaction_id", "txn", "txn_no", "order_id", "id", "reference_id", "bill_no", "invoice_no"],
    "date": ["transaction_date", "txn_date", "sale_date", "day", "expense_date", "earning_date", "paid_on"],
    "amount": ["amt", "txn_amount", "transaction_amount", "value", "total", "debit", "paid"],
    "payment_method": ["payment_mode", "mode", "method", "payment_type", "channel"],
    "status": ["txn_status", "state", "payment_status"],
    "description": ["narration", "particulars", "details", "item", "note", "remarks", "memo"],
    "category": ["type", "head", "expense_type", "expense_category"],
    "settlement_date": ["settled_on", "settled_date", "credit_date", "value_date", "payout_date_settlement"],
    "settlement_id": ["batch_id", "settlement_ref", "statement_id"],
    "utr": ["utr_no", "utr_number", "bank_ref", "bank_reference", "rrn", "reference"],
    "gross_amount": ["gross", "gross_sales", "gross_earnings", "total_amount", "sales_amount"],
    "fee": ["fees", "mdr", "commission", "charges", "platform_fee"],
    "tax": ["gst", "tax_amount", "taxes", "tds"],
    "net_amount": ["net", "net_payout", "settled_amount", "amount_settled", "net_settlement", "credited"],
    "txn_ids": ["transaction_ids", "txns", "order_ids", "included_transactions"],
    "sales_date": ["transaction_period", "for_date", "sales_day"],
    "payee": ["vendor", "supplier", "paid_to", "merchant"],
    "platform": ["app", "company", "source"],
    "incentive": ["bonus", "incentives", "surge"],
    "deduction": ["deductions", "penalty", "penalties"],
    "trips": ["orders", "deliveries", "rides", "jobs"],
    "hours": ["hours_worked", "online_hours"],
    "payout_date": ["payment_date", "transfer_date", "paid_date"],
}
_STATUS = {"success": "success", "successful": "success", "paid": "success", "settled": "success", "completed": "success",
           "captured": "success", "done": "success", "failed": "failed", "failure": "failed", "declined": "failed",
           "refund": "refund", "refunded": "refund", "reversed": "refund", "pending": "pending", "processing": "pending",
           "held": "held", "on_hold": "held"}
_METHOD = {"upi": "UPI", "paytm_upi": "UPI", "card": "card", "credit_card": "card", "debit_card": "card", "wallet": "wallet",
           "paytm_wallet": "wallet", "cash": "cash", "netbanking": "netbanking", "net_banking": "netbanking"}


def norm_header(h) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(h).strip().lower()).strip("_")


def _canon_for(h: str) -> str | None:
    n = norm_header(h)
    if n in ALIASES or any(n == c for c in ALIASES):
        return n
    for canon, al in ALIASES.items():
        if n in al:
            return canon
    return None


def suggest_mapping(headers: Iterable[str], doc_type: str) -> dict:
    """canonical field -> source header (or None). The user can correct it in the UI."""
    spec = DOC_TYPES[doc_type]
    fields = spec["required"] + spec["optional"]
    hs = list(headers)
    mapping, used = {}, set()
    for f in fields:
        hit = next((h for h in hs if h not in used and norm_header(h) == f), None)
        if hit is None:
            hit = next((h for h in hs if h not in used and norm_header(h) in ALIASES.get(f, [])), None)
        mapping[f] = hit
        if hit is not None:
            used.add(hit)
    return mapping


def detect_doc_type(headers: Iterable[str], persona: str | None = None) -> dict:
    """Suggest a document type from the headers (limited to the user's persona when given). 'ambiguous' means the user must choose."""
    hs = list(headers)
    scores = []
    for t, spec in DOC_TYPES.items():
        if persona and spec["persona"] not in (persona, "both"):
            continue
        m = suggest_mapping(hs, t)
        req = sum(1 for f in spec["required"] if m[f]) / len(spec["required"])
        opt = sum(1 for f in spec["optional"] if m[f]) / max(1, len(spec["optional"]))
        scores.append((t, round(req + 0.5 * opt, 3), req))
    scores.sort(key=lambda s: -s[1])
    best = scores[0]
    ambiguous = best[2] < 1 or (len(scores) > 1 and scores[1][2] == 1 and best[1] - scores[1][1] < 0.15)
    return dict(suggested=best[0] if best[2] == 1 else None, ambiguous=ambiguous,
                ranking=[dict(doc_type=t, score=s) for t, s, _ in scores])


# ---------------------------------------------------------------- upload validation
def safe_filename(name: str | None) -> str:
    base = os.path.basename(name or "upload")
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base)[:100]
    return base or "upload"


def validate_upload(filename: str | None, data: bytes, max_bytes: int = MAX_BYTES) -> str:
    ext = os.path.splitext(safe_filename(filename))[1].lower()
    if ext not in ALLOWED_EXT:
        raise FileRejected(f"Unsupported file type '{ext or 'none'}'. Upload a CSV, XLSX or text-based PDF.")
    if not data:
        raise FileRejected("The file is empty.")
    if len(data) > max_bytes:
        raise FileRejected(f"The file is larger than the {max_bytes // (1024 * 1024)} MB limit.")
    if ext == ".csv" and b"\x00" in data[:8192]:
        raise FileRejected("This does not look like a text CSV file (binary content found).")
    if ext == ".xlsx" and data[:4] != b"PK\x03\x04":
        raise FileRejected("This file is not a valid XLSX workbook.")
    if ext == ".pdf" and data[:5] != b"%PDF-":
        raise FileRejected("This file is not a valid PDF.")
    return ext


# ---------------------------------------------------------------- parsing
def read_table(data: bytes, ext: str) -> tuple[pd.DataFrame, list[str]]:
    """Return a DataFrame of strings plus parser warnings."""
    warnings: list[str] = []
    try:
        if ext == ".csv":
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = data.decode("latin-1")
                warnings.append("File is not UTF-8; it was read as Latin-1. Check special characters in the preview.")
            df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False, nrows=MAX_ROWS + 1, skipinitialspace=True)
        elif ext == ".xlsx":
            df = _read_xlsx(data)
        elif ext == ".pdf":
            df, warnings = _read_pdf(data)
        else:
            raise FileRejected("Unsupported file type.")
    except FileRejected:
        raise
    except Exception as e:  # corrupt files, parser errors
        raise FileRejected(f"The file could not be read ({type(e).__name__}). Check that it is not corrupted.") from e
    if df.empty or len(df.columns) < 2:
        raise FileRejected("No table with a header row and data rows was found.")
    if len(df) > MAX_ROWS:
        raise FileRejected(f"Too many rows (limit {MAX_ROWS:,}). Split the file and upload in parts.")
    df.columns = [str(c).strip() for c in df.columns]
    return df, warnings


def _read_xlsx(data: bytes) -> pd.DataFrame:
    import openpyxl
    wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    rows = []
    for i, r in enumerate(ws.iter_rows(values_only=True)):
        if i > MAX_ROWS + 1:
            break
        rows.append(["" if v is None else (v.date().isoformat() if isinstance(v, datetime) else v.isoformat() if isinstance(v, date) else str(v)) for v in r])
    wb.close()
    if not rows:
        raise FileRejected("The workbook is empty.")
    return pd.DataFrame(rows[1:], columns=[c or f"column_{i}" for i, c in enumerate(rows[0])], dtype=str)


def _read_pdf(data: bytes) -> tuple[pd.DataFrame, list[str]]:
    import pdfplumber
    lines: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages[:MAX_PDF_PAGES]:
            txt = page.extract_text(layout=True) or ""
            lines += [ln.strip() for ln in txt.splitlines() if ln.strip()]
    if sum(len(l) for l in lines) < 20:
        raise NeedsOCR("This PDF has no readable text (it looks scanned). OCR is not configured in this prototype; "
                       "upload the CSV export instead.")
    split = [re.split(r"\s{2,}|\t", ln) for ln in lines]
    hdr_i = next((i for i, cells in enumerate(split) if len(cells) >= 2 and sum(1 for c in cells if _canon_for(c)) >= 2), None)
    if hdr_i is None:
        raise FileRejected("No table header was found in this PDF. Upload a CSV, or a PDF whose table has column titles.")
    header, rows, skipped = split[hdr_i], [], 0
    for cells in split[hdr_i + 1:]:
        if len(cells) == len(header):
            rows.append(cells)
        else:
            skipped += 1
    warnings = [f"{skipped} PDF line(s) did not match the table columns and were skipped. Review the preview."] if skipped else []
    return pd.DataFrame(rows, columns=header, dtype=str), warnings


# ---------------------------------------------------------------- normalisation
_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%Y/%m/%d", "%d/%m/%y", "%d-%m-%y")


def parse_date(raw) -> date:
    """Day-first (Indian) convention for numeric dates, documented in the UI. Raises ValueError if unparseable."""
    s = str(raw).strip().split(" ")[0] if re.match(r"^\d{4}-\d{2}-\d{2}[ T]", str(raw).strip()) else str(raw).strip()
    s = s[:10] if re.match(r"^\d{4}-\d{2}-\d{2}T", s) else s
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"unrecognised date: {raw!r}")


_FORMULA_START = ("=", "+", "-", "@", "\t", "\r")


def sanitize_cell(v, max_len: int = 200) -> str:
    """Neutralise CSV/Excel formula injection and control characters in free-text fields."""
    s = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", "" if v is None else str(v)).strip()
    s = re.sub(r"\s+", " ", s)[:max_len]
    return "'" + s if s.startswith(_FORMULA_START) else s


def _row_key(doc_type: str, rec: dict) -> tuple[str, str]:
    """(key, kind). kind 'id' = a real identifier; 'content' = hash of fields (possible duplicate only)."""
    if doc_type == "sales":
        return f"sales:{rec['txn_id']}", "id"
    if doc_type == "settlements" and (rec.get("utr") or rec.get("settlement_id")):
        return f"settlements:{rec.get('utr') or rec.get('settlement_id')}", "id"
    if doc_type == "payouts" and rec.get("utr"):
        return f"payouts:{rec['utr']}", "id"
    parts = [doc_type] + [str(rec.get(k, "")) for k in sorted(rec) if k in
                          ("date", "settlement_date", "payout_date", "amount", "net_amount", "gross_amount", "description", "category", "payee", "platform")]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:24], "content"


@dataclass
class ImportPreview:
    doc_type: str
    file_name: str
    batch_id: str
    accepted: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)
    duplicates: list[dict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def summary(self) -> dict:
        return dict(doc_type=self.doc_type, rows_read=len(self.accepted) + len(self.rejected) + len(self.duplicates),
                    accepted=len(self.accepted), rejected=len(self.rejected), duplicates=len(self.duplicates),
                    flagged=sum(1 for r in self.accepted if r["flags"]), can_import=bool(self.accepted))


def build_preview(df: pd.DataFrame, doc_type: str, mapping: dict, *, file_name: str, batch_id: str,
                  existing_keys: Iterable[str] = (), parser_warnings: Iterable[str] = ()) -> ImportPreview:
    """Normalise rows into canonical records. The caller must show this preview and obtain confirmation before saving."""
    spec = DOC_TYPES[doc_type]
    prev = ImportPreview(doc_type, safe_filename(file_name), batch_id, warnings=list(parser_warnings))
    missing_map = [f for f in spec["required"] if not mapping.get(f)]
    if missing_map:
        raise FileRejected("Map these required columns before continuing: " + ", ".join(missing_map))
    bad_cols = [h for h in mapping.values() if h and h not in df.columns]
    if bad_cols:
        raise FileRejected(f"Mapped column(s) not found in the file: {', '.join(bad_cols)}")
    seen, existing = set(), set(existing_keys)
    for idx, raw in enumerate(df.to_dict("records")):
        line = idx + 2  # header is line 1
        reasons, rec, flags = [], {}, []
        get = lambda f: (str(raw.get(mapping[f], "")).strip() if mapping.get(f) else "")
        for f in spec["required"] + spec["optional"]:
            v = get(f)
            if v == "":
                if f in spec["required"]:
                    reasons.append(f"missing {f}")
                continue
            try:
                if f.endswith("date") or f == "date":
                    rec[f] = parse_date(v).isoformat()
                elif f in spec["money"]:
                    rec[f] = parse_amount(v)
                elif f == "status":
                    rec[f] = _STATUS.get(norm_header(v), "unknown")
                    if rec[f] == "unknown":
                        flags.append(f"unrecognised status '{sanitize_cell(v, 30)}'")
                elif f == "payment_method":
                    rec[f] = _METHOD.get(norm_header(v), "other")
                elif f == "txn_ids":
                    rec[f] = [sanitize_cell(x, 60) for x in re.split(r"[;,|]\s*", v) if x.strip()]
                elif f in ("trips", "hours"):
                    rec[f] = float(v)
                    if rec[f] < 0:
                        raise ValueError(f"{f} is negative")
                elif f in ("txn_id", "settlement_id", "utr"):
                    rec[f] = sanitize_cell(v, 60)
                else:
                    rec[f] = sanitize_cell(v)
            except ValueError as e:
                reasons.append(f"{f}: {e}")
        if not reasons:
            for f in ("amount", "gross_amount"):
                if f in rec and rec[f] <= 0:
                    reasons.append(f"{f} must be greater than zero")
            for f in ("net_amount", "fee", "tax", "incentive", "deduction"):
                if f in rec and rec[f] < 0:
                    reasons.append(f"{f} must not be negative")
            if doc_type == "earnings" and "net_amount" not in rec:
                pass  # never invent a net figure
        if reasons:
            prev.rejected.append(dict(row_number=line, reasons=reasons, raw={k: sanitize_cell(v, 60) for k, v in raw.items()}))
            continue
        if doc_type == "settlements" and {"gross_amount", "net_amount"} <= rec.keys():
            gap = rec["gross_amount"] - rec.get("fee", Decimal(0)) - rec.get("tax", Decimal(0)) - rec["net_amount"]
            if abs(gap) > Decimal("0.01"):
                flags.append(f"totals_inconsistent: gross − fee − tax − net = {gap}")
        if doc_type == "earnings" and {"gross_amount", "net_amount"} <= rec.keys():
            gap = rec["gross_amount"] + rec.get("incentive", Decimal(0)) - rec.get("deduction", Decimal(0)) - rec["net_amount"]
            if abs(gap) > Decimal("0.01"):
                flags.append(f"totals_inconsistent: gross + incentive − deduction − net = {gap}")
        key, kind = _row_key(doc_type, rec)
        rec.update(row_number=line, source_ref=f"{prev.file_name}:row{line}", row_key=key, flags=flags)
        if key in seen or key in existing:
            prev.duplicates.append(dict(rec, kind="exact_id" if kind == "id" else "possible",
                                        reason="already imported" if key in existing else "repeated in this file"))
            continue
        seen.add(key)
        prev.accepted.append(rec)
    if prev.rejected:
        prev.warnings.append(f"{len(prev.rejected)} row(s) were rejected and will not be imported. See the reasons.")
    if any(r["flags"] for r in prev.accepted):
        prev.warnings.append("Some rows have inconsistent totals or unknown values. They are flagged, not corrected.")
    return prev


def template_csv(doc_type: str) -> str:
    samples = {
        "sales": ["T1001,2026-12-01,450.00,UPI,success,Blouse stitching,tailoring", "T1002,2026-12-01,1200.00,card,success,Kurta,tailoring"],
        "settlements": ["2026-12-02,1646.00,UTR000001,1650.00,4.00,0.00,2026-12-01,\"T1001,T1002\""],
        "expenses": ["2026-12-01,3200.00,supplier,Fabric purchase,Sharma Textiles,UPI"],
        "earnings": ["2026-12-01,QuickBite,900.00,100.00,50.00,950.00,14,8"],
        "payouts": ["2026-12-03,5400.00,UTR000777,QuickBite,success"],
        "personal_expenses": ["2026-12-01,150.00,food,Lunch,"],
    }
    order = {
        "sales": ["txn_id", "date", "amount", "payment_method", "status", "description", "category"],
        "settlements": ["settlement_date", "net_amount", "utr", "gross_amount", "fee", "tax", "sales_date", "txn_ids"],
        "expenses": ["date", "amount", "category", "description", "payee", "payment_method"],
        "earnings": ["date", "platform", "gross_amount", "incentive", "deduction", "net_amount", "trips", "hours"],
        "payouts": ["payout_date", "amount", "utr", "platform", "status"],
        "personal_expenses": ["date", "amount", "category", "description", "payee"],
    }
    return ",".join(order[doc_type]) + "\n" + "\n".join(samples[doc_type]) + "\n"
