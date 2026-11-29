"""Market-data service. Development source: yfinance (unofficial, delayed). Nothing here invents prices:
if the source fails, callers get a MarketDataError and the UI shows 'Not Connected' / the error."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time as dtime, timedelta, timezone
import pandas as pd

SOURCE = "yfinance (unofficial, delayed)"
TTL_OK, TTL_FAIL = 300, 60  # seconds
_cache: dict = {}
_lock = threading.Lock()
_last_ok = 0.0


class MarketDataError(Exception):
    pass


IST = timezone(timedelta(hours=5, minutes=30))
BAR_FINAL_AT = dtime(16, 0)   # NSE trades until 15:30; by 16:00 IST today's daily bar is final


def completed_only(df: pd.DataFrame, now: datetime | None = None) -> pd.DataFrame:
    """Drops today's daily bar while the Indian session may still be running (weekdays before 16:00 IST).
    Signals and backtests must use finished days only: a half-finished bar has a moving price and unfinished
    volume, and the backtester never sees such a bar, so a live signal built on one is not what was tested."""
    if len(df) == 0:
        return df
    now = now or datetime.now(IST)
    last = df.index[-1]
    last_day = last.date() if hasattr(last, "date") else last
    if last_day == now.date() and now.weekday() < 5 and now.time() < BAR_FINAL_AT:
        return df.iloc[:-1]
    return df


def to_yf(symbol: str) -> str:
    s = symbol.strip().upper()
    return s if s.startswith("^") or "." in s else s + ".NS"  # bare symbols are NSE


def status() -> str:
    return SOURCE if time.time() - _last_ok < 3600 else "Not Connected"


def fetch_history(symbol: str, interval: str = "1d", period: str = "2y") -> pd.DataFrame:
    global _last_ok
    key, now = (symbol.upper(), interval, period), time.time()
    with _lock:
        hit = _cache.get(key)
    if hit and now - hit[0] < (TTL_OK if hit[1] is not None else TTL_FAIL):
        if hit[1] is None:
            raise MarketDataError(hit[2])
        return hit[1]

    def fail(msg: str):
        with _lock:
            _cache[key] = (time.time(), None, msg)
        raise MarketDataError(msg)

    try:
        import yfinance as yf
    except ImportError:
        fail("yfinance is not installed")
    try:
        raw = yf.Ticker(to_yf(symbol)).history(period=period, interval=interval, auto_adjust=False, timeout=15)
    except Exception as e:
        fail(f"Data source error: {type(e).__name__}")
    if raw is None or raw.empty:
        fail(f"No data found for {symbol.upper()}")
    df = raw.rename(columns=str.lower)
    if not {"open", "high", "low", "close", "volume"} <= set(df.columns):
        fail("Unexpected data format from source")
    df = df[["open", "high", "low", "close", "volume"]].dropna(subset=["close"])
    if getattr(df.index, "tz", None) is not None:
        df.index = df.index.tz_localize(None)
    if len(df) < 2:
        fail(f"Not enough data for {symbol.upper()}")
    with _lock:
        _cache[key] = (time.time(), df, "")
        _last_ok = time.time()
    return df


def fetch_many(symbols: list[str], period: str = "2y", completed: bool = False) -> dict:
    """symbol -> DataFrame, or MarketDataError instance when that symbol failed.
    completed=True drops today's unfinished bar (use it for signals and backtests, not for live prices)."""
    def one(s):
        try:
            d = fetch_history(s, period=period)
            return s, (completed_only(d) if completed else d)
        except MarketDataError as e:
            return s, e
    with ThreadPoolExecutor(max_workers=4) as ex:
        return dict(ex.map(one, symbols))
