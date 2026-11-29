"""Keeps paper trading honest. A paper trade is only worth something if it is filled near a real price.
Without this, typing an entry below the market and a target below the market makes the next auto-exit check
"hit the target" for a profit that never existed. Pure functions apart from latest_price (one market-data read)."""
from decimal import Decimal

from .market_data import MarketDataError, fetch_history

MAX_DEVIATION_PCT = Decimal("2")   # a paper fill must be within this % of the latest price


class PriceGuardError(ValueError):
    """Message is safe to show the person."""


def latest_price(symbol: str) -> Decimal | None:
    """Latest price from the market-data source (delayed), or None when it is unavailable. Never estimated."""
    try:
        return Decimal(str(round(float(fetch_history(symbol)["close"].iloc[-1]), 2)))
    except MarketDataError:
        return None


def check_near_market(price, market, what: str = "Price", max_pct: Decimal = MAX_DEVIATION_PCT) -> Decimal:
    """Returns the price as a Decimal, or raises PriceGuardError if there is no market price or it is too far away."""
    if market is None or Decimal(str(market)) <= 0:
        raise PriceGuardError("No market price is available right now, so a paper trade cannot be recorded honestly. Try again in a minute.")
    p, m = Decimal(str(price)), Decimal(str(market))
    dev = abs(p - m) / m * 100
    if dev > max_pct:
        raise PriceGuardError(f"{what} {p:.2f} is {dev:.1f}% away from the latest price {m:.2f}. Paper trades must be within "
                              f"{max_pct}% of the market, otherwise the results mean nothing.")
    return p
