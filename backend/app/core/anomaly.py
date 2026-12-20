"""Unusual-transaction detection (IsolationForest ranking + understandable reasons) and duplicate detection.
Results are 'worth reviewing', never 'fraud'. Each finding carries a review status the user can change."""
from __future__ import annotations
import numpy as np, pandas as pd
from sklearn.ensemble import IsolationForest

MIN_ROWS = 20


def find_duplicates(df: pd.DataFrame, id_col: str = "txn_id") -> list[dict]:
    """Exact: repeated IDs. Possible: same date + amount + description with different IDs (or no ID)."""
    out = []
    if id_col in df.columns:
        for k, g in df[df[id_col].astype(str) != ""].groupby(id_col):
            if len(g) > 1:
                out.append(dict(kind="exact_id", key=str(k), rows=g.index.tolist(), review_status="pending"))
    cols = [c for c in ("date", "amount", "description") if c in df.columns]
    if len(cols) >= 2:
        for k, g in df.groupby(cols):
            if len(g) > 1 and not (id_col in df.columns and g[id_col].nunique() == 1 and g[id_col].iloc[0] != ""):
                out.append(dict(kind="possible", key="|".join(map(str, k if isinstance(k, tuple) else (k,))), rows=g.index.tolist(), review_status="pending"))
    return out


def detect_unusual(df: pd.DataFrame, group_col: str = "category", top: int = 10, contamination: float = 0.05) -> list[dict]:
    """df needs date, amount (+ optional category). Returns findings with plain-language reasons."""
    if len(df) < MIN_ROWS:
        return []
    d = df.copy()
    d["amount"] = d["amount"].astype(float)
    d["date"] = pd.to_datetime(d["date"])
    g = d[group_col] if group_col in d.columns else pd.Series("all", index=d.index)
    med = d.groupby(g)["amount"].transform("median")
    mad = d.groupby(g)["amount"].transform(lambda x: (x - x.median()).abs().median()).clip(lower=1.0)
    d["robust_z"] = (d["amount"] - med) / (1.4826 * mad)
    d["ratio"] = d["amount"] / med.clip(lower=1.0)
    per_day = d.groupby(d["date"].dt.date)["amount"].transform("count")
    X = np.column_stack([np.log1p(d["amount"]), d["robust_z"].clip(-10, 10), np.log1p(per_day)])
    flag = IsolationForest(n_estimators=200, contamination=contamination, random_state=0).fit(X).predict(X) == -1
    typical_day = float(per_day.median())
    out = []
    for i in d.index[flag]:
        r, reasons = d.loc[i], []
        if r["robust_z"] > 3.5 and r["ratio"] >= 2:
            reasons.append(f"Amount ₹{r['amount']:,.0f} is {r['ratio']:.1f}× the usual ₹{med[i]:,.0f} for '{g[i]}'.")
        if per_day[i] >= max(4, 3 * typical_day):
            reasons.append(f"{int(per_day[i])} transactions on this day vs a usual {typical_day:.0f}.")
        if reasons:
            out.append(dict(index=i, date=r["date"].date().isoformat(), amount=round(float(r["amount"]), 2), category=str(g[i]),
                            reasons=reasons, score=round(float(max(r["robust_z"], 0)), 1), review_status="pending",
                            note="Unusual compared with your own history. This is not a finding of fraud."))
    return sorted(out, key=lambda x: -x["score"])[:top]
