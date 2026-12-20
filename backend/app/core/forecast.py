"""Sales and gig-income forecasting with honest evaluation.
Models: weekday-seasonal moving average (baseline), ridge regression (trend + weekday), optional XGBoost (only with enough data).
The best model is chosen by rolling holdout WAPE and must be compared with the baseline."""
from __future__ import annotations
import numpy as np, pandas as pd
from sklearn.linear_model import Ridge

MIN_DAYS = 14
XGB_MIN_DAYS = 120


def _features(idx: pd.DatetimeIndex, t0: pd.Timestamp) -> np.ndarray:
    t = ((idx - t0).days.values / 30.0).reshape(-1, 1)
    dow = np.eye(7)[idx.dayofweek.values]
    return np.hstack([t, dow])


def seasonal_baseline(s: pd.Series, horizon: int, weeks: int = 4) -> pd.Series:
    """Mean of the same weekday over the last `weeks` weeks."""
    fut = pd.date_range(s.index[-1] + pd.Timedelta(days=1), periods=horizon)
    recent = s.iloc[-7 * weeks:]
    means = recent.groupby(recent.index.dayofweek).mean()
    overall = float(recent.mean())
    return pd.Series([float(means.get(d, overall)) for d in fut.dayofweek], index=fut)


def ridge_forecast(s: pd.Series, horizon: int) -> pd.Series:
    X, y = _features(s.index, s.index[0]), s.values
    m = Ridge(alpha=1.0).fit(X, y)
    fut = pd.date_range(s.index[-1] + pd.Timedelta(days=1), periods=horizon)
    return pd.Series(np.clip(m.predict(_features(fut, s.index[0])), 0, None), index=fut)


def xgb_forecast(s: pd.Series, horizon: int) -> pd.Series | None:
    try:
        import xgboost as xgb
    except ImportError:
        return None
    if len(s) < XGB_MIN_DAYS:
        return None
    X, y = _features(s.index, s.index[0]), s.values
    m = xgb.XGBRegressor(n_estimators=150, max_depth=3, learning_rate=0.08, subsample=0.9, random_state=0).fit(X, y)
    fut = pd.date_range(s.index[-1] + pd.Timedelta(days=1), periods=horizon)
    return pd.Series(np.clip(m.predict(_features(fut, s.index[0])), 0, None), index=fut)


def _wape(a: np.ndarray, f: np.ndarray) -> float:
    tot = float(np.abs(a).sum())
    return float(np.abs(a - f).sum() / tot) if tot > 0 else float("nan")


def prepare_daily(records: list[tuple[str, float]], fill: str = "zero") -> pd.Series:
    """records = [(iso date, amount)] -> continuous daily series. Gaps become 0 (open-every-day assumption) unless fill='nan'."""
    if not records:
        return pd.Series(dtype=float)
    s = pd.Series({pd.Timestamp(d): 0.0 for d, _ in records})
    s = pd.Series([a for _, a in records], index=pd.to_datetime([d for d, _ in records])).groupby(level=0).sum().sort_index()
    full = pd.date_range(s.index.min(), s.index.max())
    return s.reindex(full, fill_value=0.0 if fill == "zero" else np.nan).astype(float)


def forecast_sales(s: pd.Series, horizon: int = 14) -> dict:
    n = len(s)
    if n < MIN_DAYS:
        mean = float(s.mean()) if n else 0.0
        fut = pd.date_range((s.index[-1] if n else pd.Timestamp.today()) + pd.Timedelta(days=1), periods=horizon)
        return dict(model="flat_average", status="insufficient_data", horizon_days=horizon, history_days=n,
                    forecast=[dict(date=d.date().isoformat(), value=round(mean, 2)) for d in fut],
                    metrics={}, beats_baseline=None,
                    limitations=[f"Only {n} days of history; at least {MIN_DAYS} are needed for a reliable forecast. Showing a flat average."])
    hold = min(horizon, max(7, n // 4))
    train, test = s.iloc[:-hold], s.iloc[-hold:]
    cands = {"seasonal_baseline": seasonal_baseline, "ridge_trend_weekday": ridge_forecast, "xgboost": xgb_forecast}
    metrics = {}
    for name, fn in cands.items():
        if len(train) < MIN_DAYS:
            continue
        pred = fn(train, hold)
        if pred is None:
            continue
        metrics[name] = dict(wape=round(_wape(test.values, pred.values), 4), mae=round(float(np.abs(test.values - pred.values).mean()), 2),
                             week_total_error=round(abs(float(pred.iloc[:7].sum()) - float(test.iloc[:7].sum())) / max(1.0, float(test.iloc[:7].sum())), 4))
    usable = {k: v for k, v in metrics.items() if v["wape"] == v["wape"]}
    best = min(usable, key=lambda k: usable[k]["wape"]) if usable else "seasonal_baseline"
    final = cands[best](s, horizon)
    base_w = usable.get("seasonal_baseline", {}).get("wape")
    limits = [f"Evaluated on the last {hold} days held out; one holdout window is a small sample.",
              "Forecasts do not know about festivals, closures, price changes or new competitors.",
              f"Based on {n} days of history; accuracy drops further out than 7 days."]
    if "xgboost" not in metrics:
        limits.append("XGBoost was not used: " + ("not installed." if n >= XGB_MIN_DAYS else f"needs at least {XGB_MIN_DAYS} days of data."))
    return dict(model=best, status="ok", horizon_days=horizon, history_days=n, holdout_days=hold,
                forecast=[dict(date=d.date().isoformat(), value=round(float(v), 2)) for d, v in final.items()],
                metrics=metrics, beats_baseline=None if best == "seasonal_baseline" or base_w is None else usable[best]["wape"] < base_w,
                limitations=limits)


def forecast_weekly_income(weekly: list[float]) -> dict:
    """Gig income: baseline mean with a variability band. Uses a linear trend only with >= 8 weeks, and says when data is sparse."""
    w = np.array(weekly, dtype=float)
    n = len(w)
    if n == 0:
        return dict(status="no_data", next_week=None, low=None, high=None, limitations=["No earnings history yet."])
    mean, sd = float(w.mean()), float(w.std())
    est, method = mean, "average of recent weeks"
    if n >= 8:
        slope, icpt = np.polyfit(np.arange(n), w, 1)
        trend = float(slope * n + icpt)
        if abs(slope) > 0.02 * mean:
            est, method = max(0.0, trend), "linear trend over recent weeks"
    lo, hi = max(0.0, est - sd), est + sd
    lim = ["The range is ±1 standard deviation of past weeks; real weeks can fall outside it.", "Platform changes, weather, festivals and illness are not modelled."]
    if n < 4:
        lim.insert(0, f"Only {n} week(s) of data: treat this as a rough guide.")
    return dict(status="ok" if n >= 4 else "sparse_data", method=method, weeks_used=n, next_week=round(est, 2), low=round(lo, 2), high=round(hi, 2), limitations=lim)
