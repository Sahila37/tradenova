"""Technical indicators (pandas only). Every value at bar t uses data up to and including t, never later
bars, so the same code is safe for backtesting. Volume average excludes the current bar on purpose."""
from dataclasses import dataclass
import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Params:
    sma_fast: int = 20
    sma_mid: int = 50
    sma_slow: int = 200
    rsi_len: int = 14
    atr_len: int = 14
    bb_len: int = 20
    bb_std: float = 2.0
    vol_avg_len: int = 20
    vol_spike_mult: float = 2.0


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    d = close.diff()
    up, dn = d.clip(lower=0), -d.clip(upper=0)
    au = up.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    ad = dn.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    out = 100 - 100 / (1 + au / ad.replace(0, np.nan))
    return out.mask((ad == 0) & (au > 0), 100.0)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def add_indicators(df: pd.DataFrame, p: Params = Params()) -> pd.DataFrame:
    o = df.copy()
    c = o["close"]
    o["sma20"], o["sma50"], o["sma200"] = (c.rolling(n).mean() for n in (p.sma_fast, p.sma_mid, p.sma_slow))
    o["ema20"], o["ema50"] = (c.ewm(span=n, adjust=False, min_periods=n).mean() for n in (p.sma_fast, p.sma_mid))
    o["rsi14"] = rsi(c, p.rsi_len)
    fast = c.ewm(span=12, adjust=False, min_periods=12).mean()
    slow = c.ewm(span=26, adjust=False, min_periods=26).mean()
    o["macd"] = fast - slow
    o["macd_signal"] = o["macd"].ewm(span=9, adjust=False, min_periods=9).mean()
    o["macd_hist"] = o["macd"] - o["macd_signal"]
    o["atr14"] = atr(o, p.atr_len)
    mid = c.rolling(p.bb_len).mean()
    sd = c.rolling(p.bb_len).std(ddof=0)
    o["bb_mid"], o["bb_upper"], o["bb_lower"] = mid, mid + p.bb_std * sd, mid - p.bb_std * sd
    o["vol_avg20"] = o["volume"].rolling(p.vol_avg_len).mean().shift(1)  # previous bars only
    o["vol_spike"] = o["volume"] > p.vol_spike_mult * o["vol_avg20"]
    return o


def trend_of(row) -> str | None:
    if pd.isna(row["sma20"]) or pd.isna(row["sma50"]):
        return None
    if row["sma20"] > row["sma50"] and row["close"] > row["sma20"]:
        return "Up"
    if row["sma20"] < row["sma50"] and row["close"] < row["sma20"]:
        return "Down"
    return "Sideways"


def _f(x, nd=2):
    return None if x is None or pd.isna(x) else round(float(x), nd)


def snapshot_row(last, bars: int) -> dict:
    """Indicator values for one bar (a row of add_indicators output). Shared by the live scanner and the backtester,
    so both make decisions from exactly the same numbers."""
    return {
        "price": _f(last["close"]), "trend": trend_of(last), "rsi": _f(last["rsi14"], 1),
        "macd": _f(last["macd"]), "macd_signal": _f(last["macd_signal"]), "macd_hist": _f(last["macd_hist"]),
        "volume": int(last["volume"]), "avg_volume": None if pd.isna(last["vol_avg20"]) else int(last["vol_avg20"]),
        "volume_spike": bool(last["vol_spike"]) if not pd.isna(last["vol_avg20"]) else None,
        "sma20": _f(last["sma20"]), "sma50": _f(last["sma50"]), "sma200": _f(last["sma200"]),
        "atr": _f(last["atr14"]), "bars": int(bars),
    }


def snapshot(df: pd.DataFrame, p: Params = Params(), ind: pd.DataFrame | None = None) -> dict:
    """Latest-bar indicator values. Pass `ind` (output of add_indicators) to avoid recomputing."""
    return snapshot_row((ind if ind is not None else add_indicators(df, p)).iloc[-1], len(df))
