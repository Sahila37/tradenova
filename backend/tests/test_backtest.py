"""Run:  python tests/test_backtest.py   (from the backend folder). Plain asserts, no test framework needed."""
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.backtest import BtParams, run  # noqa: E402
from app.indicators import Params, add_indicators, snapshot, snapshot_row  # noqa: E402

N, W = 260, 200
SLIP = 0.0005
BP = BtParams()


def flat(n=N, price=100.0):
    idx = pd.bdate_range("2023-01-02", periods=n)
    return pd.DataFrame({"open": price, "high": price + 0.5, "low": price - 0.5, "close": price, "volume": 1_000_000.0}, index=idx)


def scripted(df, entries, sells=(), stop=95.0, target=110.0):
    """BUY decision at each bar index in `entries`, SELL at `sells`."""
    def decide(i, snap):
        if i in entries:
            return {"action": "BUY", "stop_loss": stop, "target": target, "confidence": 80}
        if i in sells:
            return {"action": "SELL", "stop_loss": None, "target": None, "confidence": 80}
        return {"action": "HOLD", "stop_loss": None, "target": None, "confidence": 0}
    return decide


def approx(a, b, tol=0.02):
    assert abs(a - b) <= tol, f"{a} != {b}"


def test_no_lookahead():
    rng = np.random.default_rng(1)
    c = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.015, 320)))
    idx = pd.bdate_range("2022-01-03", periods=320)
    df = pd.DataFrame({"open": c * (1 + rng.normal(0, .003, 320)), "high": c * 1.01, "low": c * 0.99, "close": c,
                       "volume": rng.integers(5e5, 2e6, 320).astype(float)}, index=idx)
    full = add_indicators(df)
    for i in (60, 150, 230, 319):
        assert snapshot_row(full.iloc[i], i + 1) == snapshot(df.iloc[: i + 1]), f"look-ahead at bar {i}"
    print("ok  indicators at bar t are identical when later bars are removed")


def test_fills_at_next_open_not_signal_price():
    df = flat()
    df.iloc[200, df.columns.get_loc("close")] = 100.0
    df.iloc[201, df.columns.get_loc("open")] = 102.0          # next open differs from the signal close
    df.iloc[201, df.columns.get_loc("high")] = 102.5; df.iloc[201, df.columns.get_loc("low")] = 101.5
    r = run(df, bp=BP, decide=scripted(df, {200}))
    t = r["trades"][0]
    approx(t["entry"], 102 * (1 + SLIP), 0.006)
    assert t["entry_date"] == str(df.index[201].date()) and t["signal_date"] == str(df.index[200].date())
    assert t["still_open"] and t["reason"].startswith("End of data")
    print("ok  entry fills at the next day's open (+slippage); open trade flagged at end of data")


def one_trade(mod):
    df = flat()
    mod(df)
    r = run(df, bp=BP, decide=scripted(df, {200}))
    assert len(r["trades"]) == 1, r["trades"]
    return r["trades"][0], r


def set_bar(df, i, o=None, h=None, l=None, c=None):
    for k, v in (("open", o), ("high", h), ("low", l), ("close", c)):
        if v is not None:
            df.iloc[i, df.columns.get_loc(k)] = v


def test_target_stop_rules():
    t, _ = one_trade(lambda d: set_bar(d, 203, h=111.0))
    assert t["reason"] == "Target"; approx(t["exit"], 110.0)
    t, _ = one_trade(lambda d: set_bar(d, 203, l=94.0))
    assert t["reason"] == "Stop-loss"; approx(t["exit"], 95 * (1 - SLIP), 0.006)
    t, _ = one_trade(lambda d: set_bar(d, 203, h=111.0, l=94.0))
    assert t["reason"] == "Stop-loss", "when one bar touches both, the stop must win"
    t, _ = one_trade(lambda d: set_bar(d, 203, o=90.0, h=91.0, l=89.0, c=90.0))
    assert t["reason"].startswith("Stop-loss (gapped") and t["exit"] < 95; approx(t["exit"], 90 * (1 - SLIP), 0.006)
    t, _ = one_trade(lambda d: set_bar(d, 203, o=112.0, h=113.0, l=111.0, c=112.0))
    assert t["reason"].startswith("Target (gapped"); approx(t["exit"], 112.0)
    t, _ = one_trade(lambda d: set_bar(d, 201, l=94.0))
    assert t["entry_date"] == t["exit_date"] and t["reason"] == "Stop-loss", "stop is checked on the entry bar too"
    print("ok  stop/target: target limit fill, stop first on ties, gaps fill at the open, entry-bar stop")


def test_entry_skips():
    df = flat(); set_bar(df, 201, o=120.0, h=121.0, l=119.0, c=120.0)
    r = run(df, bp=BP, decide=scripted(df, {200}))
    assert r["trades"] == [] and r["metrics"]["skipped_gap"] == 1
    df = flat()
    r = run(df, bp=BtParams(max_order_value=50.0), decide=scripted(df, {200}))
    assert r["trades"] == [] and r["metrics"]["skipped_size"] == 1
    print("ok  gap past the target and too-small size are skipped, not forced")


def test_sizing_and_costs():
    df = flat(); set_bar(df, 203, h=111.0)
    r = run(df, bp=BP, decide=scripted(df, {200}))
    t = r["trades"][0]
    fill = 100 * (1 + SLIP)
    qty = int(math.floor(100000 * 0.01 / (fill - 95)))
    qty = min(qty, int(25000 // fill))
    assert t["qty"] == qty == 198, t["qty"]
    gross = qty * (110 - fill)
    costs = 0.0015 * (qty * fill + qty * 110)
    approx(t["pnl"], gross - costs, 0.05)
    approx(r["equity"][-1]["equity"], 100000 + t["pnl"], 0.05)
    print("ok  position size matches the risk-engine rule; net P&L = gross - both-side costs; equity agrees")


def test_sell_exit_next_open():
    df = flat(); set_bar(df, 206, o=103.0, h=103.5, l=102.5, c=103.0)
    r = run(df, bp=BP, decide=scripted(df, {200}, sells={205}))
    t = r["trades"][0]
    assert t["reason"] == "Sell signal" and t["exit_date"] == str(df.index[206].date())
    approx(t["exit"], 103 * (1 - SLIP), 0.006)
    print("ok  SELL signal exits at the next day's open")


def test_one_position_at_a_time():
    df = flat()
    r = run(df, bp=BP, decide=scripted(df, {200, 201, 202, 203}))
    assert len(r["trades"]) == 1
    print("ok  extra BUY signals while holding are ignored")


def test_metrics_math():
    df = flat()
    for i in (203,): set_bar(df, i, h=111.0)             # trade 1 wins at target
    for i in (213,): set_bar(df, i, l=94.0)              # trade 2 loses at stop
    r = run(df, bp=BP, decide=scripted(df, {200, 210}))
    m, tr = r["metrics"], r["trades"]
    assert m["trades"] == 2 and m["wins"] == 1 and m["losses"] == 1 and m["win_rate"] == 50.0
    approx(m["total_pnl"], sum(t["pnl"] for t in tr), 0.05)
    approx(m["profit_factor"], tr[0]["pnl"] / -tr[1]["pnl"], 0.01)
    eq = [e["equity"] for e in r["equity"]]
    assert len(eq) == r["bars_tested"] == N - W
    peak, mdd = -1e18, 0.0
    for v in eq:
        peak = max(peak, v); mdd = min(mdd, v - peak)
    approx(m["max_drawdown"], mdd, 0.05)
    approx(eq[-1], 100000 + m["total_pnl"], 0.05)
    assert m["max_drawdown"] < 0 and m["largest_loss"] < 0 < m["largest_win"]
    print("ok  win rate, profit factor, max drawdown and equity curve agree with a hand calculation")


def test_halves():
    df = flat(); set_bar(df, 203, h=111.0); set_bar(df, 243, l=94.0)
    r = run(df, bp=BP, decide=scripted(df, {200, 240}))
    h = r["halves"]
    assert h["first"]["trades"] + h["second"]["trades"] == len(r["trades"]) == 2
    assert h["first"]["pnl"] > 0 > h["second"]["pnl"], h
    assert h["split_date"] == r["equity"][int(0.6 * r["bars_tested"])]["date"]
    print("ok  halves split the same trades at a date (first half wins, second half loses here)")


def test_verdict():
    from app.backtest import verdict
    m = {"trades": 20, "losses": 8, "total_pnl": 5000.0, "profit_factor": 1.5, "max_drawdown_pct": -4.0}
    h = {"first": {"trades": 9, "pnl": 2000.0}, "second": {"trades": 11, "pnl": 3000.0}}
    assert verdict(m, h)["label"] == "Candidate"
    for bad_m, bad_h in (({**m, "trades": 10}, h), ({**m, "total_pnl": -1.0}, h), ({**m, "profit_factor": 1.1}, h),
                         (m, {**h, "second": {"trades": 11, "pnl": -5.0}}), (m, {**h, "first": {"trades": 3, "pnl": 900.0}}),
                         ({**m, "max_drawdown_pct": -12.0}, h)):
        v = verdict(bad_m, bad_h); assert v["label"] == "Not yet" and v["passed"] == 5, v
    print("ok  verdict: Candidate only when all six checks pass; each single failure blocks it")


def test_full_strategy_run():
    rng = np.random.default_rng(7)
    n = 900
    c = 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.016, n)))
    idx = pd.bdate_range("2020-01-01", periods=n)
    df = pd.DataFrame({"open": np.r_[c[0], c[:-1]] * (1 + rng.normal(0, .004, n)), "high": c * 1.012, "low": c * 0.988, "close": c,
                       "volume": rng.integers(5e5, 2e6, n).astype(float)}, index=idx)
    df["high"] = df[["open", "high", "close"]].max(axis=1); df["low"] = df[["open", "low", "close"]].min(axis=1)
    r = run(df)
    tr, m = r["trades"], r["metrics"]
    assert tr, "expected some trades on 700 tested bars"
    for a, b in zip(tr, tr[1:]):
        assert a["exit_date"] <= b["entry_date"], "positions must not overlap"
    for t in tr:
        assert t["entry_date"] > t["signal_date"], "entry must come after the signal"
        assert t["qty"] >= 1 and t["entry_date"] <= t["exit_date"]
    approx(r["equity"][-1]["equity"], 100000 + m["total_pnl"], 0.5)
    assert len(r["equity"]) == r["bars_tested"] == n - W
    print(f"ok  full strategy on {n} synthetic bars: {m['trades']} trades, win rate {m['win_rate']}%, P&L {m['total_pnl']}, "
          f"max drawdown {m['max_drawdown_pct']}%; no overlaps, no same-bar entries")


def test_trend_filter_and_variants():
    from app.strategy import StrategyConfig, analyze, version_of
    assert version_of(StrategyConfig()) == "v1.0" and StrategyConfig().require_trend == 0
    try:
        StrategyConfig.from_dict({**StrategyConfig().to_dict(), "require_trend": 2}); raise AssertionError("expected ValueError")
    except ValueError:
        pass
    rng = np.random.default_rng(3)
    n = 900
    c = 100 * np.exp(np.cumsum(rng.normal(0.0004, 0.016, n)))
    idx = pd.bdate_range("2020-01-01", periods=n)
    df = pd.DataFrame({"open": c, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": rng.integers(5e5, 2e6, n).astype(float)}, index=idx)
    on = StrategyConfig.from_dict({**StrategyConfig().to_dict(), "require_trend": 1})
    ind = add_indicators(df)
    a = run(df, StrategyConfig(), BP, ind=ind); b = run(df, on, BP, ind=ind)
    assert a["metrics"]["trades"] >= b["metrics"]["trades"], "the trend filter can only remove entries"
    assert a == run(df, StrategyConfig(), BP), "passing precomputed indicators must not change results"
    h = a["halves"]
    for k in ("first", "second"):
        assert abs((h[k]["gross_win"] - h[k]["gross_loss"]) - h[k]["pnl"]) <= 0.05
    print("ok  trend filter is off by default, validated, only removes entries; halves carry gross win/loss")


def test_validation():
    for bad in (BtParams(capital=0), BtParams(risk_pct=0), BtParams(cost_pct=5), BtParams(warmup=10), BtParams(capital=float("nan"))):
        try:
            run(flat(), bp=bad, decide=scripted(flat(), set())); raise AssertionError("expected ValueError")
        except ValueError:
            pass
    try:
        run(flat(100), bp=BP, decide=scripted(flat(100), set())); raise AssertionError("expected ValueError")
    except ValueError as e:
        assert "Not enough history" in str(e)
    print("ok  bad settings and too-short history are rejected")


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
    print("all backtest tests passed")
