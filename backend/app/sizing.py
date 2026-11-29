"""Position sizing, kept free of database code so the backtester can use it. MUST stay identical to
paper.size_position (tests compare the two)."""
from decimal import Decimal, ROUND_FLOOR


class RiskReject(Exception):
    pass


def size_position(capital, risk_pct, entry, stop, max_order_value) -> int:
    entry, stop = Decimal(entry), Decimal(stop)
    per_share = entry - stop
    if per_share <= 0:
        raise RiskReject("Stop-loss must be below entry (long trades only in Phase 1)")
    risk_amt = Decimal(capital) * Decimal(risk_pct) / 100
    qty = int((risk_amt / per_share).to_integral_value(ROUND_FLOOR))
    qty = min(qty, int(Decimal(max_order_value) / entry))
    if qty < 1:
        raise RiskReject("Risk limit allows less than 1 share")
    return qty
