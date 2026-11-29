"""Checks open paper positions against their stop-loss and target and closes the ones that were hit."""
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .exits import check_exit
from .market_data import MarketDataError, fetch_many
from .models import BotLog, Position, RiskSettings
from .paper import PositionGone, close_paper, state_of
from .security import current_user

router = APIRouter()


@router.post("/paper/check-exits")
def check_exits(u=Depends(current_user), db: Session = Depends(get_db)):
    pos = db.scalars(select(Position).where(Position.user_id == u.id, Position.mode == "paper")).all()
    out = {"checked": len(pos), "closed": [], "waiting": [], "skipped": []}
    if not pos:
        return out
    # Copy what we need now: another tab may close a position while this loop runs, and a closed row cannot be re-read.
    rows = [(p.id, p.symbol, float(p.entry), float(p.stop_loss), float(p.target), p.opened_at.date()) for p in pos]
    data = fetch_many(sorted({r[1] for r in rows}))
    for pid, sym, entry, stop, target, opened in rows:
        d = data.get(sym)
        if d is None or isinstance(d, MarketDataError):
            out["waiting"].append({"symbol": sym, "why": "No price available right now"}); continue
        price, pdate = float(d["close"].iloc[-1]), d.index[-1].date()
        v = check_exit(entry, stop, target, price, pdate, opened)
        if v.action == "exit":
            try:
                t = close_paper(db, u.id, pid, Decimal(str(round(v.price, 2))))
            except PositionGone:                        # closed meanwhile by another tab: nothing to do
                continue
            db.add(BotLog(user_id=u.id, event="auto_exit", detail={"symbol": t.symbol, "reason": v.reason, "price": v.price, "pnl": float(t.pnl)}))
            db.commit()
            out["closed"].append({"symbol": t.symbol, "reason": v.reason, "price": v.price, "pnl": float(t.pnl)})
        elif v.action == "wait":
            out["waiting"].append({"symbol": sym, "why": v.reason})
        elif v.action == "skip":
            out["skipped"].append({"symbol": sym, "why": v.reason})
    if out["closed"]:                                   # a bad day switches live trading off by itself
        rs = db.get(RiskSettings, u.id)
        st = state_of(db, u.id)
        if rs and st.pnl_today <= -Decimal(rs.max_daily_loss) and (rs.master_switch or rs.live_mode):
            rs.master_switch = False; rs.live_mode = False
            db.add(BotLog(user_id=u.id, event="auto_halt", detail={"loss_today": float(-st.pnl_today)})); db.commit()
            out["halted"] = True
    return out
