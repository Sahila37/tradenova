"""The risk engine (Phase 5). Pure Python: no database, no network, no AI. Given your limits, what you already have
open and a proposed order, it returns a checklist. EVERY rule is evaluated (not just the first failure) so the
person sees the whole picture. A "block" failure stops the order; a "warn" failure is shown but does not stop it.
Paper orders and, later, live orders must both go through evaluate()."""
from dataclasses import dataclass, field
from decimal import Decimal

from .sizing import RiskReject, size_position

# Fixed safety rails (not user settings, so a typo in Settings cannot switch them off).
MIN_STOP_PCT = Decimal("0.5")    # a stop closer than this to entry is inside normal price noise
MAX_STOP_PCT = Decimal("15")     # a stop further than this means a very small position or a very wide gamble
MIN_REWARD_RISK = Decimal("1.5")


@dataclass(frozen=True)
class Limits:
    capital: Decimal
    risk_per_trade_pct: Decimal
    max_positions: int
    max_trades_per_day: int
    max_daily_loss: Decimal
    max_order_value: Decimal
    master_switch: bool = False
    live_mode: bool = False


@dataclass(frozen=True)
class State:
    open_symbols: tuple = ()
    open_risk: Decimal = Decimal(0)       # sum of qty x (entry - stop) over open positions: the loss if every stop hits
    exposure: Decimal = Decimal(0)        # sum of qty x entry over open positions
    trades_today: int = 0
    pnl_today: Decimal = Decimal(0)       # realised P&L of trades closed today


@dataclass
class Result:
    approved: bool
    qty: int
    risk_amount: Decimal
    value: Decimal
    checks: list = field(default_factory=list)   # {id, label, ok, level, detail}

    def blocked_reasons(self):
        return [c["detail"] for c in self.checks if not c["ok"] and c["level"] == "block"]

    def warnings(self):
        return [c["detail"] for c in self.checks if not c["ok"] and c["level"] == "warn"]


def evaluate(lim: Limits, st: State, symbol: str, entry, stop, target, mode: str = "paper") -> Result:
    symbol = symbol.strip().upper()
    entry, stop, target = Decimal(str(entry)), Decimal(str(stop)), Decimal(str(target))
    checks = []

    def add(id_, label, ok, detail, level="block"):
        checks.append({"id": id_, "label": label, "ok": bool(ok), "level": level, "detail": detail})

    if mode == "live":
        add("live_gate", "Live trading allowed", lim.master_switch and lim.live_mode,
            "Live orders need Live mode AND the master switch ON" if not (lim.master_switch and lim.live_mode) else "Live mode and master switch are on")

    prices_ok = entry > 0 and stop > 0 and target > 0
    add("prices", "Prices make sense", prices_ok and stop < entry < target,
        "Long trades only: stop-loss must be below entry and target above entry" if not (prices_ok and stop < entry < target)
        else "Stop below entry, target above entry")
    if not (prices_ok and stop < entry < target):
        return Result(False, 0, Decimal(0), Decimal(0), checks)       # the rest of the maths would be meaningless

    stop_pct = (entry - stop) / entry * 100
    add("stop_distance", "Stop distance is sensible", MIN_STOP_PCT <= stop_pct <= MAX_STOP_PCT,
        f"Stop is {stop_pct:.2f}% below entry; allowed range is {MIN_STOP_PCT}% to {MAX_STOP_PCT}%")
    rr = (target - entry) / (entry - stop)
    add("reward_risk", "Reward is worth the risk", rr >= MIN_REWARD_RISK,
        f"Reward/risk is {rr:.2f}; at least {MIN_REWARD_RISK} is required")

    add("positions", "Room for another position", len(st.open_symbols) < lim.max_positions,
        f"{len(st.open_symbols)} of {lim.max_positions} positions are already open" if len(st.open_symbols) >= lim.max_positions
        else f"{len(st.open_symbols)} of {lim.max_positions} positions open")
    add("duplicate", "Not already holding it", symbol not in st.open_symbols, f"A position in {symbol} is already open" if symbol in st.open_symbols else "No open position in this symbol")
    add("trades_today", "Daily trade limit", st.trades_today < lim.max_trades_per_day,
        f"{st.trades_today} of {lim.max_trades_per_day} trades used today")
    add("daily_loss", "Daily loss limit", st.pnl_today > -lim.max_daily_loss,
        f"Loss today is already {-st.pnl_today:.0f} of the {lim.max_daily_loss:.0f} limit" if st.pnl_today <= -lim.max_daily_loss
        else f"Loss limit not hit (P&L today {st.pnl_today:.0f})")

    qty, risk_amount, value = 0, Decimal(0), Decimal(0)
    try:
        qty = size_position(lim.capital, lim.risk_per_trade_pct, entry, stop, lim.max_order_value)
        risk_amount, value = qty * (entry - stop), qty * entry
        add("size", "Position size", True, f"{qty} shares, risking about {risk_amount:.0f} ({value:.0f} invested)")
    except RiskReject as e:
        add("size", "Position size", False, str(e))

    if qty:
        add("exposure", "No borrowed money", st.exposure + value <= lim.capital,
            f"Open positions plus this order would be {st.exposure + value:.0f}, more than your capital of {lim.capital:.0f}")
        worst = -min(st.pnl_today, Decimal(0)) + st.open_risk + risk_amount
        add("worst_case", "Worst case today", worst <= lim.max_daily_loss,
            f"If every stop hit, the loss would be about {worst:.0f}, above your daily limit of {lim.max_daily_loss:.0f}", level="warn")

    approved = all(c["ok"] or c["level"] == "warn" for c in checks)
    return Result(approved, qty, risk_amount, value, checks)   # qty is what it WOULD be, even when blocked (for what-if checks)
