"""Run:  python tests/test_dip.py   (from the backend folder)."""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.backtest import BtParams, run  # noqa: E402
from app.dip import DipConfig, make_decide, market_ok_for  # noqa: E402
from app.indicators import add_indicators, snapshot_row  # noqa: E402


def series(tail, n=300, seed=1):
    rng = np.random.default_rng(seed)
    r = np.r_[rng.normal(0.003, 0.004, n - len(tail)), tail]
    c = 100 * np.exp(np.cumsum(r))
    idx = pd.bdate_range("2023-01-02", periods=n)
    return pd.DataFrame({"open": c, "high": c * 1.005, "low": c * 0.995, "close": c, "volume": 1e6}, index=idx)


DIP = [-0.025, -0.025, -0.02, -0.02, -0.01, 0.015]          # strong uptrend, 5 down days, then a bounce day
OK = np.ones(300, bool)


def call(df, cfg=DipConfig(), ok=OK, i=None):
    ind = add_indicators(df)
    i = len(df) - 1 if i is None else i
    return make_decide(ind, cfg, ok)(i, snapshot_row(ind.iloc[i], i + 1)), ind


def test_buys_the_bounce_after_a_dip_in_an_uptrend():
    d, _ = call(series(DIP))
    assert d["action"] == "BUY" and d["stop_loss"] < d["target"]
    df = series(DIP); price = df["close"].iloc[-1]
    assert d["stop_loss"] < price < d["target"]
    risk = price - d["stop_loss"]
    assert abs((d["target"] - price) - 1.5 * risk) < 0.02, "target is 1.5 times the risk"
    print("ok  strong stock + recent dip + bounce day = BUY, with stop below and target 1.5x the risk above")


def test_no_buy_without_each_condition():
    assert call(series(DIP[:-1]))[0]["action"] == "HOLD", "still falling, no bounce yet"
    assert call(series(DIP), ok=np.zeros(300, bool))[0]["action"] == "HOLD", "market filter says no"
    assert call(series(DIP), cfg=DipConfig(market_filter=False), ok=None)[0]["action"] == "BUY", "filter off: ignores the market"
    assert call(series([0.001] * 6))[0]["action"] != "BUY", "no dip at all"
    down = series([0.0] * 6); down["close"] = down["close"].iloc[0] * np.linspace(1, 0.4, 300)
    down["open"] = down["high"] = down["low"] = down["close"]
    assert call(down)[0]["action"] == "HOLD", "a downtrending stock is never bought"
    print("ok  each condition matters: no bounce, market filter off, no dip, or a weak stock all stop the buy")


def test_sells_when_the_bounce_has_run():
    d, _ = call(series([0.03] * 6, seed=3))
    assert d["action"] == "SELL"
    print("ok  RSI at 65 or more gives SELL (exit if holding)")


def test_filter_needs_data_and_aligns_without_lookahead():
    try:
        make_decide(add_indicators(series(DIP)), DipConfig(), None); raise AssertionError("expected ValueError")
    except ValueError:
        pass
    nidx = pd.bdate_range("2022-01-03", periods=400)
    nc = pd.Series(np.r_[np.linspace(100, 200, 300), np.linspace(200, 120, 100)], index=nidx)
    sidx = pd.bdate_range("2023-01-02", periods=300)
    ok = market_ok_for(sidx, nc)
    assert ok.dtype == bool and len(ok) == 300
    sma = nc.rolling(200).mean()
    for k in (0, 50, 120, 250):
        d = sidx[k]
        ref = nc[:d]; ref_ok = bool(ref.iloc[-1] > ref.rolling(200).mean().iloc[-1])
        assert ok[k] == ref_ok, k
    # a value that only exists LATER must never leak backwards
    assert not market_ok_for(sidx[:5], nc[nc.index < sidx[0]].iloc[:50]).any(), "no index history = no buying"
    print("ok  the market filter uses only index values on or before each date; no data means no buying")


def test_no_lookahead_in_decisions():
    df = series(DIP)
    ind_full = add_indicators(df)
    full = make_decide(ind_full, DipConfig(), OK)
    for cut in (260, 280, 295):
        part = df.iloc[:cut + 1]
        ip = add_indicators(part)
        a = make_decide(ip, DipConfig(), OK[:cut + 1])(cut, snapshot_row(ip.iloc[cut], cut + 1))
        b = full(cut, snapshot_row(ind_full.iloc[cut], cut + 1))
        assert a == b, cut
    print("ok  a decision at bar t is identical when later bars are removed")


def test_runs_in_the_backtester():
    rng = np.random.default_rng(5)
    n = 900
    c = 100 * np.exp(np.cumsum(rng.normal(0.0006, 0.017, n)))
    idx = pd.bdate_range("2020-01-01", periods=n)
    df = pd.DataFrame({"open": c * (1 + rng.normal(0, .003, n)), "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 1e6}, index=idx)
    df["high"] = df[["open", "high", "close"]].max(axis=1); df["low"] = df[["open", "low", "close"]].min(axis=1)
    ind = add_indicators(df)
    r = run(df, bp=BtParams(), ind=ind, decide=make_decide(ind, DipConfig(), np.ones(n, bool)))
    assert r["metrics"]["trades"] >= 1
    for t in r["trades"]:
        assert t["entry_date"] > t["signal_date"] and t["qty"] >= 1
    print(f"ok  full run on 900 synthetic bars: {r['metrics']['trades']} trades; entries come after signals")


def test_aggregate_adds_up_and_skips_bad_symbols():
    import app.backtest as bt
    bt.verdict = lambda m, h: {"label": "Not yet"}              # the checklist has its own tests; here only the adding-up is checked
    from app.backtest import aggregate
    def res(pnl1, pnl2, w1, l1, w2, l2, total, bh):
        return {"metrics": {"total_pnl": total, "buy_hold_pnl": bh, "trades": 4},
                "halves": {"first": {"trades": 2, "pnl": pnl1, "gross_win": w1, "gross_loss": l1},
                           "second": {"trades": 2, "pnl": pnl2, "gross_win": w2, "gross_loss": l2}}}
    R = {"A": res(100.0, -50.0, 150.0, 50.0, 10.0, 60.0, 50.0, 1000.0), "B": res(40.0, 20.0, 60.0, 20.0, 30.0, 10.0, 60.0, -200.0)}
    def runner(s):
        if s == "C": raise ValueError("Not enough history")
        return R[s]
    out = aggregate({"A": 1, "B": 1, "C": 1}, runner)
    assert out["stocks_tested"] == 2 and out["stocks_profitable"] == 2 and out["trades"] == 8
    assert out["older"] == {"trades": 4, "pnl": 140.0, "profit_factor": 3.0}          # (150+60)/(50+20)
    assert out["newer"] == {"trades": 4, "pnl": -30.0, "profit_factor": 0.57}         # (10+30)/(60+10)
    assert out["total_pnl"] == 110.0 and out["buy_hold_pnl"] == 800.0
    assert aggregate({}, runner)["older"]["profit_factor"] is None, "no trades: profit factor is unknown, not zero"
    print("ok  aggregate adds trades and money across stocks, pools profit factor correctly, skips short histories")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all dip tests passed")
