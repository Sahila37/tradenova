"""Paper trading + position sizing. The risk check here is the same gate live orders will pass through later."""
from decimal import Decimal
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from .models import Position, Trade, RiskSettings, BotLog
from .risk import Limits, State, evaluate
from .sizing import RiskReject, size_position  # noqa: F401  (RiskReject is imported from here by main.py)

def limits_of(rs: RiskSettings) -> Limits:
    return Limits(Decimal(rs.capital), Decimal(rs.risk_per_trade_pct), rs.max_positions, rs.max_trades_per_day,
                  Decimal(rs.max_daily_loss), Decimal(rs.max_order_value), bool(rs.master_switch), bool(rs.live_mode))

def state_of(db: Session, uid: int) -> State:
    pos = db.scalars(select(Position).where(Position.user_id == uid)).all()
    today = func.date(Trade.closed_at) == func.current_date()
    n = db.scalar(select(func.count()).select_from(Trade).where(Trade.user_id == uid, today))
    pnl = db.scalar(select(func.coalesce(func.sum(Trade.pnl), 0)).where(Trade.user_id == uid, today))
    return State(tuple(p.symbol for p in pos), sum((Decimal(p.qty) * (p.entry - p.stop_loss) for p in pos), Decimal(0)),
                 sum((Decimal(p.qty) * p.entry for p in pos), Decimal(0)), int(n), Decimal(pnl))

def open_paper(db: Session, uid: int, rs: RiskSettings, symbol, entry, stop, target, version="manual") -> Position:
    symbol = symbol.strip().upper()
    db.execute(select(RiskSettings).where(RiskSettings.user_id == uid).with_for_update())  # serialize orders per user
    res = evaluate(limits_of(rs), state_of(db, uid), symbol, entry, stop, target, "paper")
    if not res.approved:
        db.add(BotLog(user_id=uid, event="order_blocked", detail={"symbol": symbol, "reasons": res.blocked_reasons()}))
        db.commit()
        raise RiskReject("; ".join(res.blocked_reasons()))
    entry, stop, target = Decimal(str(entry)), Decimal(str(stop)), Decimal(str(target))
    p = Position(user_id=uid, symbol=symbol, qty=res.qty, entry=entry, stop_loss=stop, target=target, strategy_version=version)
    db.add(p); db.add(BotLog(user_id=uid, event="paper_open", detail={"symbol": symbol, "qty": res.qty, "risk": float(res.risk_amount), "warnings": res.warnings()}))
    db.commit(); return p

class PositionGone(Exception):
    """The position was already closed (another tab or request got there first)."""


def close_paper(db: Session, uid: int, pos, exit_price) -> Trade:
    """pos may be a Position or just its id. Closing is serialized per user and re-checks that the position still
    exists, so two tabs (or a tab plus the Close button) can never write two trades for one position."""
    pid = pos if isinstance(pos, int) else pos.id
    exit_price = Decimal(exit_price)
    db.execute(select(RiskSettings).where(RiskSettings.user_id == uid).with_for_update())   # same lock open_paper takes
    live = db.scalar(select(Position).where(Position.id == pid, Position.user_id == uid).execution_options(populate_existing=True))
    if live is None:
        db.rollback()                                   # release the lock
        raise PositionGone("This position was already closed")
    t = Trade(user_id=uid, symbol=live.symbol, qty=live.qty, entry=live.entry, exit=exit_price,
              pnl=(exit_price - live.entry) * live.qty, strategy_version=live.strategy_version, mode="paper")
    db.add(t); db.delete(live)
    db.add(BotLog(user_id=uid, event="paper_close", detail={"symbol": live.symbol, "pnl": float(t.pnl)}))
    db.commit(); return t
