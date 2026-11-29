"""Automatic stop-loss and target exits for PAPER positions (Phase 7). Pure Python: no database, no network.
Honest about its limits: prices come from a free, delayed source and are checked once a minute while TradeNova is
open in a browser, so a fill happens at the price SEEN at that moment (which can be beyond the stop), never at the
exact stop or target. This is practice-money behaviour; real exits will use Groww's own stop orders."""
from dataclasses import dataclass
from datetime import date

MAX_DEVIATION_PCT = 25.0   # a price this far from entry almost always means a typo in the entry, not a real move


@dataclass(frozen=True)
class Verdict:
    action: str            # "exit" | "hold" | "wait" | "skip"
    reason: str = ""       # "stop" | "target" for exits, a plain sentence for wait/skip
    price: float | None = None


def check_exit(entry: float, stop: float, target: float, price: float | None, price_date: date | None, opened_on: date) -> Verdict:
    if price is None or price <= 0 or price_date is None:
        return Verdict("wait", "No price available right now")
    if price_date < opened_on:
        return Verdict("wait", "Latest price is older than this position, waiting for a fresh one")
    if abs(price - entry) / entry * 100 > MAX_DEVIATION_PCT:
        return Verdict("skip", f"Price {price:.2f} is more than {MAX_DEVIATION_PCT:.0f}% away from the entry {entry:.2f}. Check the entry price. Not closed automatically")
    if price <= stop:
        return Verdict("exit", "stop", price)
    if price >= target:
        return Verdict("exit", "target", price)
    return Verdict("hold")
