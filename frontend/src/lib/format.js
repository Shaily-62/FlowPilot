/** Indian digit grouping: 1234567.5 -> ₹12,34,567.50 (no decimals when whole). */
export function inr(value, { sign = false } = {}) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "—";
  const n = Number(value);
  const neg = n < 0;
  const abs = Math.abs(n);
  const [whole, frac] = abs.toFixed(2).split(".");
  let head = whole.slice(0, -3), tail = whole.slice(-3);
  const groups = [];
  while (head.length > 2) { groups.unshift(head.slice(-2)); head = head.slice(0, -2); }
  if (head) groups.unshift(head);
  const grouped = whole.length > 3 ? [...groups, tail].join(",") : whole;
  const body = "₹" + grouped + (frac === "00" ? "" : "." + frac);
  if (neg) return "−" + body;
  return sign && n > 0 ? "+" + body : body;
}

export function shortInr(v) {
  const n = Number(v);
  if (Math.abs(n) >= 1e5) return `₹${(n / 1e5).toFixed(1)}L`;
  if (Math.abs(n) >= 1e3) return `₹${(n / 1e3).toFixed(0)}k`;
  return `₹${Math.round(n)}`;
}

export function day(iso) {
  if (!iso) return "—";
  const d = new Date(iso + (iso.length === 10 ? "T00:00:00" : ""));
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

export function dayFull(iso) {
  if (!iso) return "—";
  const d = new Date(iso + (iso.length === 10 ? "T00:00:00" : ""));
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function newKey() {
  return (globalThis.crypto?.randomUUID?.() ?? `k-${Date.now()}-${Math.random().toString(36).slice(2)}`);
}
