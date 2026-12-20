"""Money helpers. Ingestion, reconciliation and the wallet ledger use Decimal, never float."""
from __future__ import annotations
import re
from decimal import Decimal, ROUND_HALF_UP

CENT = Decimal("0.01")
_CURRENCY = re.compile(r"(?i)(₹|rs\.?|inr)")
_NUMBER = re.compile(r"^[+-]?\d+(\.\d+)?$")


def q2(x) -> Decimal:
    return Decimal(x).quantize(CENT, ROUND_HALF_UP)


def parse_amount(raw) -> Decimal:
    """Parse an amount string like '₹1,23,456.50', 'Rs 500' or '(500)'. Raises ValueError if ambiguous."""
    if raw is None:
        raise ValueError("amount is empty")
    if isinstance(raw, bool):
        raise ValueError("amount is not a number")
    if isinstance(raw, (int, Decimal)):
        return q2(raw)
    if isinstance(raw, float):
        if raw != raw or raw in (float("inf"), float("-inf")):
            raise ValueError("amount is not a finite number")
        raw = repr(raw)
    s = str(raw).strip()
    if not s:
        raise ValueError("amount is empty")
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg, s = True, s[1:-1]
    s = _CURRENCY.sub("", s).replace(",", "").replace(" ", "")
    if not _NUMBER.match(s):
        raise ValueError(f"not a valid amount: {raw!r}")
    if "." in s and len(s.split(".")[1]) > 2:
        raise ValueError(f"more than 2 decimal places: {raw!r}")
    d = Decimal(s)
    return q2(-d if neg else d)


def fmt_inr(x) -> str:
    """Format with Indian digit grouping: 1234567.5 -> ₹12,34,567.50"""
    d = q2(x)
    neg, d = d < 0, abs(d)
    whole, frac = str(d).split(".")
    if len(whole) > 3:
        head, tail, groups = whole[:-3], whole[-3:], []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    out = "₹" + whole + ("" if frac == "00" else "." + frac)
    return "-" + out if neg else out
