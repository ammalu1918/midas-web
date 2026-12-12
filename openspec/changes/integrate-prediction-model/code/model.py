"""Midas prediction algorithm: statistical base model + bounded agent adjustment.

Design rules
- Numbers come from code. The agent supplies a thesis score in [-1, 1] and a confidence in [0, 1].
- The agent score is a FEATURE with a learned, shrunk weight that starts at zero. It only gets weight if it
  improves out-of-sample prediction of what the base model missed.
- Everything is walk-forward: a prediction for date t uses only labels that were fully known at t.
- Output is an expected excess return, a probability of beating the benchmark, and an interval, all calibrated
  on past out-of-sample predictions only. Low-confidence names abstain.

Panel format (one row per date and ticker, features known as of that date):
  date, ticker, [FEATURES...], llm_score, llm_conf, fwd_ret
fwd_ret is the forward excess return over `horizon` periods (NaN for the latest dates, whose labels are unknown).
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import Ridge

FEATURES = ["mom_12_1", "mom_3", "vol_60", "value", "quality"]


def zscore_by_date(df: pd.DataFrame, cols: list[str], clip: float = 3.0) -> pd.DataFrame:
    """Cross-sectional z-scores per date, so features are comparable across time. Uses only same-date data."""
    out = df.copy()
    g = out.groupby("date")[cols]
    out[cols] = ((out[cols] - g.transform("mean")) / g.transform("std").replace(0, np.nan)).clip(-clip, clip)
    out[cols] = out[cols].fillna(0.0)
    return out


def rank_target(df: pd.DataFrame) -> pd.Series:
    """Cross-sectional rank of forward return in [-0.5, 0.5]; robust to outliers."""
    return df.groupby("date")["fwd_ret"].rank(pct=True) - 0.5


def run_walk_forward(
    panel: pd.DataFrame,
    horizon: int = 4,
    train_window: int = 104,
    min_train_dates: int = 52,
    alpha: float = 10.0,
    llm_shrink: float = 0.5,
    llm_min_t: float = 2.0,
    min_conf: float = 0.3,
    abstain_abs_score: float = 0.05,
) -> pd.DataFrame:
    """Return one prediction row per (date, ticker) with base, llm weight, final score and calibrated outputs."""
    p = zscore_by_date(panel.sort_values(["date", "ticker"]).reset_index(drop=True), FEATURES)
    p["y"] = rank_target(p)
    dates = sorted(p["date"].unique())
    idx = {d: i for i, d in enumerate(dates)}
    p["di"] = p["date"].map(idx)

    out_rows = []
    hist = []  # OOS records with known labels: (di, base, llm_adj, final, y_ret, y_rank)

    for i, d in enumerate(dates):
        cur = p[p["di"] == i].copy()
        # labels known at time i: rows whose date index <= i - horizon
        train = p[(p["di"] <= i - horizon) & (p["di"] > i - horizon - train_window)].dropna(subset=["y"])
        if train["di"].nunique() < min_train_dates:
            continue

        model = Ridge(alpha=alpha).fit(train[FEATURES], train["y"])
        cur["base"] = model.predict(cur[FEATURES])

        # --- agent layer: weight learned only from past OOS residuals, shrunk, and gated by a t-stat ---
        h = pd.DataFrame(hist, columns=["di", "ticker", "base", "x", "y", "ret"])
        h = h[h["di"] <= i - horizon]
        w = 0.0
        if len(h) >= 500:
            resid = h["y"] - h["base"]
            x = h["x"].to_numpy()
            denom = float((x * x).sum())
            if denom > 0:
                w_hat = float((x * resid).sum() / denom)
                se = float(np.sqrt(((resid - w_hat * x) ** 2).sum() / max(len(h) - 1, 1) / denom))
                t = w_hat / se if se > 0 else 0.0
                if t >= llm_min_t and w_hat > 0:
                    w = w_hat * llm_shrink
        cur["x"] = (cur["llm_score"].fillna(0.0) * cur["llm_conf"].fillna(0.0)).clip(-1, 1)
        cur["final"] = cur["base"] + w * cur["x"]
        cur["llm_weight"] = w

        # --- calibration on past OOS (final score -> realized return / P(up)) ---
        if len(h) >= 500:
            fin_hist = h["base"] + w * h["x"]  # recompute with the current weight for scale consistency
            iso_r = IsotonicRegression(out_of_bounds="clip").fit(fin_hist, h["ret"])
            iso_p = IsotonicRegression(out_of_bounds="clip", y_min=0, y_max=1).fit(fin_hist, (h["ret"] > 0).astype(float))
            cur["exp_ret"] = iso_r.predict(cur["final"])
            cur["p_up"] = iso_p.predict(cur["final"])
            err_sd = float((h["ret"] - iso_r.predict(fin_hist)).std())
            cur["lo"] = cur["exp_ret"] - 1.0 * err_sd
            cur["hi"] = cur["exp_ret"] + 1.0 * err_sd
        else:
            cur["exp_ret"] = np.nan
            cur["p_up"] = np.nan
            cur["lo"] = np.nan
            cur["hi"] = np.nan

        cur["abstain"] = (cur["llm_conf"].fillna(0.0) < min_conf) | (cur["final"].abs() < abstain_abs_score) | cur["exp_ret"].isna()
        out_rows.append(cur[["date", "ticker", "base", "llm_weight", "final", "exp_ret", "p_up", "lo", "hi", "abstain", "fwd_ret"]])

        # record this date's OOS prediction for later weight and calibration fitting (label known later)
        for tk, b, xv, yv, rv in zip(cur["ticker"], cur["base"], cur["x"], cur["y"], cur["fwd_ret"]):
            hist.append((i, tk, b, xv, yv, rv))

    return pd.concat(out_rows, ignore_index=True) if out_rows else pd.DataFrame()


def information_coefficient(pred: pd.DataFrame, col: str = "final") -> pd.Series:
    """Per-date Spearman correlation between a score and the realized forward return."""
    d = pred.dropna(subset=["fwd_ret"])
    return d.groupby("date").apply(lambda g: g[col].corr(g["fwd_ret"], method="spearman"), include_groups=False)


def decile_returns(pred: pd.DataFrame, col: str = "final", n: int = 5) -> pd.Series:
    d = pred.dropna(subset=["fwd_ret"]).copy()
    d["bucket"] = d.groupby("date")[col].transform(lambda s: pd.qcut(s.rank(method="first"), n, labels=False))
    return d.groupby("bucket")["fwd_ret"].mean()
