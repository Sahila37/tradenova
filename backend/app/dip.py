"""Strategy 2: "buy the dip in a strong stock, only when the market is healthy". Long only. Deterministic.
The numbers below were written down BEFORE looking at any result and are not tuned. The point of the older/newer
test is to find out honestly whether this idea works, not to make it look good."""
from dataclasses import dataclass

import numpy as np
import pandas as pd

VERSION = "dip-v1"


@dataclass(frozen=True)
class DipConfig:
    rsi_dip: float = 40.0        # a "dip" = RSI at or below this within the last 3 bars
    rsi_exit: float = 65.0       # the bounce has run its course: exit
    atr_stop_mult: float = 2.5   # stop-loss this many ATR below the close
    rr_target: float = 1.5       # target = this many times the risk above the close
    market_filter: bool = True   # only buy while the Nifty 50 index is above its own 200-day average


def market_ok_for(stock_index: pd.DatetimeIndex, nifty_close: pd.Series) -> np.ndarray:
    """For every stock bar: is the Nifty above its 200-day average, using the latest index value ON OR BEFORE that date
    (never later). Missing = False, so no data means no buying."""
    nc = nifty_close.dropna().copy()
    nc.index = pd.to_datetime(pd.DatetimeIndex(nc.index).date)
    ok = (nc > nc.rolling(200).mean()) & nc.rolling(200).mean().notna()
    idx = pd.to_datetime(pd.DatetimeIndex(stock_index).date)
    return ok.reindex(ok.index.union(idx)).ffill().reindex(idx).fillna(False).astype(bool).to_numpy()


def make_decide(ind: pd.DataFrame, cfg: DipConfig = DipConfig(), market_ok: np.ndarray | None = None):
    """Returns decide(i, snap) for backtest.run. Uses only bars up to and including bar i."""
    rsi, close = ind["rsi14"].to_numpy(), ind["close"].to_numpy()
    if cfg.market_filter and market_ok is None:
        raise ValueError("The market filter is on but no index data was given")

    def hold():
        return {"action": "HOLD", "stop_loss": None, "target": None, "confidence": 0}

    def decide(i, snap):
        price, s50, s200, atr = snap["price"], snap["sma50"], snap["sma200"], snap["atr"]
        if i < 3 or any(x is None or (isinstance(x, float) and np.isnan(x)) for x in (price, s50, s200, atr)) or np.isnan(rsi[i]) or np.isnan(rsi[i - 1]):
            return hold()
        if rsi[i] >= cfg.rsi_exit:
            return {"action": "SELL", "stop_loss": None, "target": None, "confidence": 70}
        strong = price > s200 and s50 > s200
        dipped = np.nanmin(rsi[i - 2:i + 1]) <= cfg.rsi_dip
        turning = close[i] > close[i - 1] and rsi[i] > rsi[i - 1]
        if strong and dipped and turning and (not cfg.market_filter or bool(market_ok[i])) and atr > 0:
            stop = price - cfg.atr_stop_mult * atr
            if stop <= 0:
                return hold()
            return {"action": "BUY", "stop_loss": round(stop, 2), "target": round(price + cfg.rr_target * (price - stop), 2), "confidence": 70}
        return hold()

    return decide
