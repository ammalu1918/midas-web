"""Synthetic checks: the algorithm must find real signal, and must NOT give weight to a useless agent."""
import numpy as np
import pandas as pd

from midas.prediction.model import FEATURES, decile_returns, information_coefficient, run_walk_forward


def make_panel(n_dates=260, n_tickers=120, llm_has_info=False, seed=0):
    rng = np.random.default_rng(seed)
    dates = pd.date_range("2020-01-03", periods=n_dates, freq="W-FRI")
    rows = []
    for d in dates:
        f = {c: rng.normal(size=n_tickers) for c in FEATURES}
        hidden = rng.normal(size=n_tickers)  # information no feature captures
        noise = rng.normal(size=n_tickers)
        signal = 0.35 * f["mom_12_1"] + 0.25 * f["value"] + 0.15 * f["quality"] - 0.1 * f["vol_60"]
        fwd = 0.01 * (signal + (0.6 * hidden if llm_has_info else 0.0)) + 0.04 * noise
        llm = np.tanh(0.8 * hidden + rng.normal(size=n_tickers)) if llm_has_info else np.tanh(rng.normal(size=n_tickers))
        rows.append(pd.DataFrame({"date": d, "ticker": [f"T{i}" for i in range(n_tickers)], **f,
                                  "llm_score": llm, "llm_conf": rng.uniform(0.3, 1.0, n_tickers), "fwd_ret": fwd}))
    panel = pd.concat(rows, ignore_index=True)
    panel.loc[panel["date"] >= dates[-4], "fwd_ret"] = np.nan  # labels for the latest dates are unknown
    return panel


def test_finds_real_signal():
    pred = run_walk_forward(make_panel())
    ic = information_coefficient(pred, "base")
    assert ic.mean() > 0.05, ic.mean()
    q = decile_returns(pred, "base")
    assert q.iloc[-1] > q.iloc[0]


def test_useless_agent_gets_no_weight():
    pred = run_walk_forward(make_panel(llm_has_info=False))
    assert pred["llm_weight"].max() < 0.05, pred["llm_weight"].max()


def test_informative_agent_gets_weight_and_helps():
    pred = run_walk_forward(make_panel(llm_has_info=True))
    assert pred["llm_weight"].iloc[-1] > 0.0
    late = pred[pred["date"] >= pred["date"].sort_values().iloc[len(pred) // 2]]
    assert information_coefficient(late, "final").mean() > information_coefficient(late, "base").mean()


def test_no_lookahead_in_training():
    # changing labels of the most recent `horizon` dates must not change predictions for those dates
    panel = make_panel()
    a = run_walk_forward(panel)
    b_panel = panel.copy()
    last = sorted(b_panel["date"].unique())[-6:]
    b_panel.loc[b_panel["date"].isin(last), "fwd_ret"] = 99.0
    b = run_walk_forward(b_panel)
    ma = a[a["date"].isin(last[:1])].set_index("ticker")["base"]
    mb = b[b["date"].isin(last[:1])].set_index("ticker")["base"]
    pd.testing.assert_series_equal(ma, mb)


def test_abstains_without_calibration_history():
    pred = run_walk_forward(make_panel())
    first = pred[pred["date"] == pred["date"].min()]
    assert first["abstain"].all()
