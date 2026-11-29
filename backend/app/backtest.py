"""Backtester: replays the live strategy bar by bar over past daily prices (pure functions, no I/O).

Rules that keep it honest:
- A decision on day t uses only data up to the close of day t (the indicators never look ahead). The order is
  filled at the OPEN of day t+1, never at the price the signal was based on.
- Long only, one position at a time per symbol, like paper trading. A SELL signal means "exit if holding".
- Stop-loss and target are checked on every bar from the entry bar on. If one bar touches both, the STOP is
  assumed to hit first (the pessimistic choice). A gap through the stop fills at the open, i.e. worse than the stop.
- Position size uses the same rule as the risk engine: risk % of capital divided by (entry - stop), capped by the
  maximum order value, rounded down to whole shares.
- Costs are charged on every buy and sell (brokerage, taxes, charges as one %), plus slippage against you.
- Past results do not predict future results. The first 200 bars are skipped so the 200-day average exists."""
from dataclasses import dataclass
import math

import pandas as pd

from .indicators import Params, add_indicators, snapshot_row
from .strategy import StrategyConfig, evaluate


@dataclass(frozen=True)
class BtParams:
    capital: float = 100000.0
    risk_pct: float = 1.0
    max_order_value: float = 25000.0
    cost_pct: float = 0.15       # per side, as % of trade value (brokerage, STT, exchange and other charges, rough)
    slippage_pct: float = 0.05   # per fill, always against you
    warmup: int = 200

    def validate(self) -> None:
        for name, v in self.__dict__.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError(f"{name} must be a number")
        if self.capital <= 0 or self.max_order_value <= 0:
            raise ValueError("Capital and max order value must be positive")
        if not 0 < self.risk_pct <= 10:
            raise ValueError("Risk per trade must be between 0 and 10 %")
        if not 0 <= self.cost_pct <= 2 or not 0 <= self.slippage_pct <= 2:
            raise ValueError("Costs and slippage must be between 0 and 2 %")
        if self.warmup < 50:
            raise ValueError("Warm-up must be at least 50 bars")


def _r(x, nd=2):
    return None if x is None else round(float(x), nd)


def run(df: pd.DataFrame, cfg: StrategyConfig = StrategyConfig(), bp: BtParams = BtParams(), p: Params = Params(),
        decide=None, ind: pd.DataFrame | None = None) -> dict:
    """df: daily OHLCV with a DatetimeIndex, oldest first. `decide(i, snap)` can replace the strategy (used by tests)."""
    bp.validate()
    n = len(df)
    if n < bp.warmup + 30:
        raise ValueError(f"Not enough history: {n} daily bars, at least {bp.warmup + 30} are needed")
    ind = ind if ind is not None else add_indicators(df, p)
    O, H, L, C = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    dates = [str(d.date()) if hasattr(d, "date") else str(d) for d in df.index]
    slip, cost = bp.slippage_pct / 100, bp.cost_pct / 100

    trades, equity = [], []
    pos = None
    pending = None
    realized = 0.0
    skipped = {"gap": 0, "size": 0}
    in_market = 0

    def close_pos(i, price, reason, still_open=False):
        nonlocal pos, realized
        gross = pos["qty"] * (price - pos["entry"])
        exit_cost = pos["qty"] * price * cost
        net = gross - pos["entry_cost"] - exit_cost
        realized += gross - exit_cost            # the entry cost was already taken when the position opened
        risk = pos["qty"] * (pos["entry"] - pos["stop"])
        trades.append({
            "n": len(trades) + 1, "signal_date": pos["signal_date"], "entry_date": dates[pos["i"]], "exit_date": dates[i],
            "entry": _r(pos["entry"]), "exit": _r(price), "qty": pos["qty"], "stop_loss": _r(pos["stop"]), "target": _r(pos["target"]),
            "pnl": _r(net), "pnl_pct": _r(100 * net / (pos["qty"] * pos["entry"]), 2), "r_multiple": _r(net / risk, 2) if risk > 0 else None,
            "bars": i - pos["i"] + 1, "reason": reason, "confidence": pos["conf"], "still_open": still_open,
        })
        pos = None

    for i in range(bp.warmup, n):
        # 1) orders decided at yesterday's close are filled at today's open
        if pending is not None:
            kind = pending["kind"]
            if kind == "enter" and pos is None:
                fill = O[i] * (1 + slip)
                stop, target = pending["stop"], pending["target"]
                if not stop < fill < target:
                    skipped["gap"] += 1          # the open gapped past the stop or the target: no trade
                else:
                    qty = int(math.floor(bp.capital * bp.risk_pct / 100 / (fill - stop)))
                    qty = min(qty, int(math.floor(bp.max_order_value / fill)))
                    if qty < 1:
                        skipped["size"] += 1
                    else:
                        ec = qty * fill * cost
                        realized -= ec
                        pos = {"i": i, "entry": fill, "qty": qty, "stop": stop, "target": target, "entry_cost": ec,
                               "signal_date": dates[i - 1], "conf": pending["conf"]}
            elif kind == "exit" and pos is not None:
                close_pos(i, O[i] * (1 - slip), "Sell signal")
            pending = None

        # 2) stop and target, from the entry bar onward
        if pos is not None:
            if O[i] <= pos["stop"]:
                close_pos(i, O[i] * (1 - slip), "Stop-loss (gapped through)")
            elif L[i] <= pos["stop"]:
                close_pos(i, pos["stop"] * (1 - slip), "Stop-loss")
            elif O[i] >= pos["target"]:
                close_pos(i, O[i], "Target (gapped through)")
            elif H[i] >= pos["target"]:
                close_pos(i, pos["target"], "Target")

        # 3) end-of-day equity (open position marked at the close)
        if pos is not None:
            in_market += 1
        eq = bp.capital + realized + (pos["qty"] * (C[i] - pos["entry"]) if pos is not None else 0.0)
        equity.append(eq)

        # 4) decision at today's close, to be filled tomorrow
        if i < n - 1:
            snap = snapshot_row(ind.iloc[i], i + 1)
            d = decide(i, snap) if decide else evaluate(snap, cfg)
            if pos is None and d["action"] == "BUY" and d.get("stop_loss") is not None:
                pending = {"kind": "enter", "stop": d["stop_loss"], "target": d["target"], "conf": d["confidence"]}
            elif pos is not None and d["action"] == "SELL":
                pending = {"kind": "exit"}

    if pos is not None:                          # data ended while holding: close at the last close, flagged
        close_pos(n - 1, C[-1] * (1 - slip), "End of data (still open)", still_open=True)
        equity[-1] = bp.capital + realized

    first = bp.warmup
    sh = int(math.floor(bp.max_order_value / O[first]))
    bh_pnl = sh * (C[-1] - O[first]) - 2 * sh * O[first] * cost if sh >= 1 else None
    return {
        "params": {**bp.__dict__}, "tested_from": dates[first], "tested_to": dates[-1], "bars_tested": n - first,
        "metrics": metrics(trades, equity, bp, in_market, n - first, skipped,
                           bh_pnl=bh_pnl, bh_pct=100 * (C[-1] / O[first] - 1)),
        "trades": trades,
        "halves": halves(trades, dates[first + int(0.6 * (n - first))]),
        "equity": [{"date": dates[first + k], "equity": _r(v)} for k, v in enumerate(equity)],
    }


def halves(trades: list, split_date: str) -> dict:
    """Same trades, split at a date: trades that ended before it vs on/after it. A strategy worth trusting should hold up in both."""
    def part(ts):
        pn = [t["pnl"] for t in ts]
        gl = -sum(x for x in pn if x <= 0)
        return {"trades": len(ts), "pnl": _r(sum(pn)), "gross_win": _r(sum(x for x in pn if x > 0)), "gross_loss": _r(gl), "win_rate": _r(100 * sum(1 for x in pn if x > 0) / len(ts), 1) if ts else None,
                "profit_factor": _r(sum(x for x in pn if x > 0) / gl, 2) if gl > 0 else None}
    return {"split_date": split_date, "first": part([t for t in trades if t["exit_date"] < split_date]),
            "second": part([t for t in trades if t["exit_date"] >= split_date])}


def metrics(trades, equity, bp: BtParams, in_market: int, bars: int, skipped: dict, bh_pnl, bh_pct) -> dict:
    pnls = [t["pnl"] for t in trades]
    wins, losses = [x for x in pnls if x > 0], [x for x in pnls if x <= 0]
    gw, gl = sum(wins), -sum(losses)
    peak, mdd, mdd_pct = equity[0] if equity else bp.capital, 0.0, 0.0
    for v in equity:
        peak = max(peak, v)
        mdd, mdd_pct = (v - peak, 100 * (v - peak) / peak) if v - peak < mdd else (mdd, mdd_pct)
    total = sum(pnls)
    rs = [t["r_multiple"] for t in trades if t["r_multiple"] is not None]
    return {
        "trades": len(trades), "wins": len(wins), "losses": len(losses),
        "win_rate": _r(100 * len(wins) / len(trades), 1) if trades else None,
        "total_pnl": _r(total), "return_pct": _r(100 * total / bp.capital, 2),
        "avg_win": _r(gw / len(wins)) if wins else None, "avg_loss": _r(-gl / len(losses)) if losses else None,
        "largest_win": _r(max(pnls)) if pnls else None, "largest_loss": _r(min(pnls)) if pnls else None,
        "profit_factor": _r(gw / gl, 2) if gl > 0 else None,        # None = no losing trades (or no trades)
        "expectancy": _r(total / len(trades)) if trades else None,   # average net P&L per trade
        "avg_r": _r(sum(rs) / len(rs), 2) if rs else None,
        "max_drawdown": _r(mdd), "max_drawdown_pct": _r(mdd_pct, 2),
        "avg_bars_held": _r(sum(t["bars"] for t in trades) / len(trades), 1) if trades else None,
        "time_in_market_pct": _r(100 * in_market / bars, 1) if bars else None,
        "skipped_gap": skipped["gap"], "skipped_size": skipped["size"],
        "buy_hold_pnl": _r(bh_pnl), "buy_hold_pct": _r(bh_pct, 2),
    }


def verdict(m: dict, h: dict) -> dict:
    """Fixed, visible checklist: a stock is a 'Candidate' only if the rules passed all of it on past data.
    It is a filter against obvious losers, not a promise. With 50 stocks a few will pass by luck alone."""
    def half_ok(x):
        return x["trades"] >= 5 and x["pnl"] is not None and x["pnl"] > 0
    pf = m["profit_factor"]
    checks = [
        (m["trades"] >= 15, f"At least 15 trades, so it is not luck of a few ({m['trades']})"),
        (m["total_pnl"] > 0, f"Made money after costs ({m['total_pnl']:+,.0f})"),
        ((pf is None and m["trades"] > 0 and m["losses"] == 0) or (pf is not None and pf >= 1.2),
         f"Profit factor at least 1.2 ({'no losses' if pf is None else pf})"),
        (half_ok(h["first"]), f"Profitable in the older 60% of the period ({h['first']['trades']} trades, {h['first']['pnl']:+,.0f})" if h["first"]["pnl"] is not None else "Profitable in the older 60% of the period"),
        (half_ok(h["second"]), f"Profitable in the newer 40% of the period ({h['second']['trades']} trades, {h['second']['pnl']:+,.0f})" if h["second"]["pnl"] is not None else "Profitable in the newer 40% of the period"),
        (m["max_drawdown_pct"] >= -10, f"Largest fall from a peak is within 10% ({m['max_drawdown_pct']}%)"),
    ]
    return {"label": "Candidate" if all(ok for ok, _ in checks) else "Not yet", "passed": sum(1 for ok, _ in checks if ok),
            "total": len(checks), "checks": [{"ok": bool(ok), "text": t} for ok, t in checks]}


def profit_factor(win, loss):
    return round(win / loss, 2) if loss > 0 else None


def aggregate(inds: dict, runner) -> dict:
    """Runs `runner(symbol)` on every symbol and adds the results up: trades and profit/loss in the older 60% and
    newer 40% of each stock's history, profit factors, stocks passing the checklist, and buy-and-hold for context."""
    agg = {"first": [0, 0.0, 0.0, 0.0], "second": [0, 0.0, 0.0, 0.0]}   # trades, pnl, gross win, gross loss
    tested = prof = cands = 0
    bh = 0.0
    for s in inds:
        try:
            r = runner(s)
        except ValueError:
            continue
        tested += 1
        prof += r["metrics"]["total_pnl"] > 0
        cands += verdict(r["metrics"], r["halves"])["label"] == "Candidate"
        bh += r["metrics"].get("buy_hold_pnl") or 0
        for k in agg:
            h = r["halves"][k]
            agg[k][0] += h["trades"]; agg[k][1] += h["pnl"] or 0; agg[k][2] += h["gross_win"] or 0; agg[k][3] += h["gross_loss"] or 0
    half = lambda k: {"trades": agg[k][0], "pnl": round(agg[k][1], 2), "profit_factor": profit_factor(agg[k][2], agg[k][3])}
    return {"stocks_tested": tested, "stocks_profitable": int(prof), "candidates": int(cands), "older": half("first"), "newer": half("second"),
            "total_pnl": round(agg["first"][1] + agg["second"][1], 2), "trades": agg["first"][0] + agg["second"][0], "buy_hold_pnl": round(bh, 2)}
