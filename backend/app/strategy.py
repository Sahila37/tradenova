"""Deterministic strategy engine (pure functions, no I/O). Turns one indicator snapshot into a BUY / SELL / HOLD
decision with a 0-100 confidence score, ATR-based entry/stop/target and the reasons behind it.

Scoring: six weighted conditions per direction; the weights must total 100, so the score IS the confidence.
Nothing here places orders. Risk checks and execution live elsewhere (risk engine, broker adapter)."""
import hashlib
import json
import math
from dataclasses import dataclass, asdict, fields

import pandas as pd

from .indicators import Params, add_indicators, snapshot

TICK = 0.05  # NSE equity tick size

LABELS = {
    "w_trend_cross": "Weight: 20-day vs 50-day average", "w_price_sma20": "Weight: price vs 20-day average",
    "w_long_trend": "Weight: price vs 200-day average", "w_rsi": "Weight: RSI range", "w_macd": "Weight: MACD",
    "w_volume": "Weight: volume", "min_confidence": "Minimum confidence", "strong_confidence": "Strong confidence",
    "buy_rsi_low": "BUY RSI low", "buy_rsi_high": "BUY RSI high", "sell_rsi_low": "SELL RSI low",
    "sell_rsi_high": "SELL RSI high", "vol_mult": "Volume multiple", "atr_stop_mult": "Stop distance (ATR multiples)",
    "rr_target": "Target (risk/reward multiple)", "require_trend": "Trend filter",
}
WEIGHT_KEYS = ("w_trend_cross", "w_price_sma20", "w_long_trend", "w_rsi", "w_macd", "w_volume")


@dataclass(frozen=True)
class StrategyConfig:
    w_trend_cross: float = 20
    w_price_sma20: float = 15
    w_long_trend: float = 10
    w_rsi: float = 20
    w_macd: float = 20
    w_volume: float = 15
    min_confidence: float = 65
    strong_confidence: float = 80
    buy_rsi_low: float = 50
    buy_rsi_high: float = 70
    sell_rsi_low: float = 30
    sell_rsi_high: float = 50
    vol_mult: float = 1.2
    atr_stop_mult: float = 2.0
    rr_target: float = 2.0
    require_trend: float = 0   # 1 = a BUY also needs the 20-day average above the 50-day (SELL: below). 0 = off

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d, strict: bool = True) -> "StrategyConfig":
        """strict=True (user input): unknown keys are rejected. strict=False (stored versions): unknown keys are
        ignored and missing keys take defaults, so old versions keep loading after new settings are added."""
        if not isinstance(d, dict):
            raise ValueError("Strategy settings must be an object")
        names = {f.name for f in fields(cls)}
        unknown = sorted(set(d) - names)
        if strict and unknown:
            raise ValueError(f"Unknown setting: {unknown[0]}")
        base = asdict(cls())
        base.update({k: v for k, v in d.items() if k in names})
        for k, v in base.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise ValueError(f"{LABELS[k]} must be a number")
        cfg = cls(**{k: float(v) for k, v in base.items()})
        cfg.validate()
        return cfg

    def validate(self) -> None:
        for k in WEIGHT_KEYS:
            if not 0 <= getattr(self, k) <= 100:
                raise ValueError(f"{LABELS[k]} must be between 0 and 100")
        total = sum(getattr(self, k) for k in WEIGHT_KEYS)
        if abs(total - 100) > 1e-6:
            raise ValueError(f"Score weights must add up to 100 (they add up to {total:g})")
        if not 10 <= self.min_confidence <= 100:
            raise ValueError("Minimum confidence must be between 10 and 100")
        if not self.min_confidence <= self.strong_confidence <= 100:
            raise ValueError("Strong confidence must be at least the minimum confidence and at most 100")
        for side in ("buy", "sell"):
            lo, hi = getattr(self, f"{side}_rsi_low"), getattr(self, f"{side}_rsi_high")
            if not 0 <= lo < hi <= 100:
                raise ValueError(f"{side.upper()} RSI range must satisfy 0 <= low < high <= 100")
        if not 0.5 <= self.vol_mult <= 5:
            raise ValueError("Volume multiple must be between 0.5 and 5")
        if not 0.5 <= self.atr_stop_mult <= 6:
            raise ValueError("Stop distance must be between 0.5 and 6 ATR")
        if not 1 <= self.rr_target <= 6:
            raise ValueError("Target risk/reward must be between 1 and 6")
        if self.require_trend not in (0, 1):
            raise ValueError("Trend filter must be 0 (off) or 1 (on)")


def _tick(x: float) -> float:
    return round(round(x / TICK) * TICK, 2)


def _f(x, nd=2):
    return round(float(x), nd)


def _components(s: dict, cfg: StrategyConfig, side: str) -> list[dict]:
    buy = side == "BUY"
    price, s20, s50, s200, rsi = s["price"], s["sma20"], s["sma50"], s.get("sma200"), s["rsi"]
    lo, hi = (cfg.buy_rsi_low, cfg.buy_rsi_high) if buy else (cfg.sell_rsi_low, cfg.sell_rsi_high)
    av, vol = s.get("avg_volume"), s.get("volume")

    def comp(key, ok, w, yes, no):
        return {"key": key, "ok": bool(ok), "points": w if ok else 0.0, "max": w, "text": yes if ok else no}

    out = [
        comp("trend_cross", s20 > s50 if buy else s20 < s50, cfg.w_trend_cross,
             f"20-day average ({_f(s20)}) is {'above' if buy else 'below'} the 50-day ({_f(s50)}): short-term trend is {'up' if buy else 'down'}",
             f"20-day average ({_f(s20)}) is not {'above' if buy else 'below'} the 50-day ({_f(s50)})"),
        comp("price_sma20", price > s20 if buy else price < s20, cfg.w_price_sma20,
             f"Price {_f(price)} is {'above' if buy else 'below'} the 20-day average ({_f(s20)})",
             f"Price {_f(price)} is not {'above' if buy else 'below'} the 20-day average ({_f(s20)})"),
    ]
    if s200 is None:
        out.append(comp("long_trend", False, cfg.w_long_trend, "", "200-day average unavailable (not enough price history)"))
    else:
        out.append(comp("long_trend", price > s200 if buy else price < s200, cfg.w_long_trend,
                        f"Price is {'above' if buy else 'below'} the 200-day average ({_f(s200)}): long-term trend agrees",
                        f"Price is not {'above' if buy else 'below'} the 200-day average ({_f(s200)}): long-term trend disagrees"))
    out.append(comp("rsi", lo <= rsi <= hi, cfg.w_rsi,
                    f"RSI {_f(rsi, 1)} is inside the {'bullish' if buy else 'bearish'} range {lo:g} to {hi:g}",
                    f"RSI {_f(rsi, 1)} is outside the {'bullish' if buy else 'bearish'} range {lo:g} to {hi:g}"))
    out.append(comp("macd", s["macd"] > s["macd_signal"] if buy else s["macd"] < s["macd_signal"], cfg.w_macd,
                    f"MACD is {'above' if buy else 'below'} its signal line: momentum is {'rising' if buy else 'falling'}",
                    f"MACD is not {'above' if buy else 'below'} its signal line"))
    if av is None or vol is None:
        out.append(comp("volume", False, cfg.w_volume, "", "Average volume unavailable"))
    else:
        out.append(comp("volume", vol >= cfg.vol_mult * av, cfg.w_volume,
                        f"Volume {vol:,} is at least {cfg.vol_mult:g}x its recent average ({av:,})",
                        f"Volume {vol:,} is below {cfg.vol_mult:g}x its recent average ({av:,})"))
    return out


def _levels(price: float, atr, side: str, cfg: StrategyConfig):
    if atr is None or atr <= 0:
        return None
    risk = cfg.atr_stop_mult * atr
    sign = 1 if side == "BUY" else -1
    entry, stop, target = _tick(price), _tick(price - sign * risk), _tick(price + sign * cfg.rr_target * risk)
    ordered = stop < entry < target if side == "BUY" else target < entry < stop
    if stop <= 0 or target <= 0 or not ordered:
        return None
    return entry, stop, target, round(abs(target - entry) / abs(entry - stop), 2)


NEEDED = ("price", "sma20", "sma50", "rsi", "macd", "macd_signal")


def evaluate(s: dict, cfg: StrategyConfig = StrategyConfig()) -> dict:
    """s is an indicator snapshot (see indicators.snapshot). Returns a JSON-serializable decision."""
    base = {"action": "HOLD", "strength": "Ignore", "confidence": 0, "buy_score": 0.0, "sell_score": 0.0, "side": None,
            "entry": None, "stop_loss": None, "target": None, "risk_reward": None, "reasons": [], "against": []}
    if any(s.get(k) is None for k in NEEDED):
        base["against"] = ["Not enough price history yet (at least 50 daily bars are needed for the 50-day average)"]
        return base

    buy_c, sell_c = _components(s, cfg, "BUY"), _components(s, cfg, "SELL")
    buy_score, sell_score = sum(c["points"] for c in buy_c), sum(c["points"] for c in sell_c)
    if buy_score >= cfg.min_confidence and buy_score > sell_score:
        action = "BUY"
    elif sell_score >= cfg.min_confidence and sell_score > buy_score:
        action = "SELL"
    else:
        action = "HOLD"
    blocked = None
    if cfg.require_trend and action != "HOLD":
        up = s["sma20"] > s["sma50"]
        if (action == "BUY" and not up) or (action == "SELL" and up):
            blocked = f"Trend filter is on: the 20-day average is not {'above' if action == 'BUY' else 'below'} the 50-day, so no {action}"
            action = "HOLD"
    side = "SELL" if sell_score > buy_score else "BUY"  # leading direction, used for reasons even on HOLD
    score = max(buy_score, sell_score)
    tied = buy_score == sell_score and score >= cfg.min_confidence
    strength = "Mixed" if tied else "Strong" if score >= cfg.strong_confidence else "Moderate" if score >= cfg.min_confidence else "Ignore"

    against = []
    price, s20, atr, rsi = s["price"], s["sma20"], s.get("atr"), s["rsi"]
    if side == "BUY":
        if rsi > cfg.buy_rsi_high:
            against.append(f"RSI {_f(rsi, 1)} is above {cfg.buy_rsi_high:g}: the stock may be overbought")
        if atr and price > s20 + 2 * atr:
            against.append("Price is more than 2 ATR above its 20-day average: the move may be extended")
    else:
        if rsi < cfg.sell_rsi_low:
            against.append(f"RSI {_f(rsi, 1)} is below {cfg.sell_rsi_low:g}: the stock may be oversold and bounce")
        if atr and price < s20 - 2 * atr:
            against.append("Price is more than 2 ATR below its 20-day average: the fall may be extended")

    out = {**base, "action": action, "strength": strength, "confidence": int(round(score)),
           "buy_score": round(buy_score, 1), "sell_score": round(sell_score, 1), "side": side,
           "reasons": buy_c if side == "BUY" else sell_c, "against": ([blocked] if blocked else []) + against}
    if action != "HOLD":
        lv = _levels(price, atr, action, cfg)
        if lv is None:
            out["against"].append("Entry, stop and target could not be calculated (volatility data unavailable or too small)")
        else:
            out["entry"], out["stop_loss"], out["target"], out["risk_reward"] = lv
    return out


BASE_VERSION = "v1.0"


def version_of(cfg: StrategyConfig) -> str:
    """Default parameters are 'v1.0'. Any other parameter set gets a stable label derived from its values, so
    signals made with different settings can never be mixed up in a performance comparison later."""
    if cfg == StrategyConfig():
        return BASE_VERSION
    h = hashlib.sha1(json.dumps(cfg.to_dict(), sort_keys=True).encode()).hexdigest()[:8]
    return f"{BASE_VERSION}-{h}"


def analyze(df: pd.DataFrame, cfg: StrategyConfig = StrategyConfig(), p: Params = Params()) -> dict:
    """Indicator snapshot + strategy decision for the latest bar of a price history."""
    snap = snapshot(df, p, ind=add_indicators(df, p))
    return {**snap, **evaluate(snap, cfg), "version": version_of(cfg)}
