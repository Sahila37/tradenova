"""Risk engine endpoints: today's usage of every limit, and a what-if check that never places anything."""
from decimal import Decimal
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .db import get_db
from .models import RiskSettings
from .paper import limits_of, state_of
from .risk import MAX_STOP_PCT, MIN_REWARD_RISK, MIN_STOP_PCT, evaluate
from .security import current_user

router = APIRouter()


class CheckIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9&\-]+$")
    entry: Decimal = Field(gt=0)
    stop_loss: Decimal = Field(gt=0)
    target: Decimal = Field(gt=0)


def _rs(db, u):
    rs = db.get(RiskSettings, u.id)
    if rs is None:
        rs = RiskSettings(user_id=u.id); db.add(rs); db.commit(); db.refresh(rs)
    return rs


@router.get("/risk/status")
def status(u=Depends(current_user), db: Session = Depends(get_db)):
    lim, st = limits_of(_rs(db, u)), state_of(db, u.id)
    loss_today = max(Decimal(0), -st.pnl_today)
    gauge = lambda name, used, limit, unit: {"name": name, "used": float(used), "limit": float(limit), "unit": unit,
                                             "pct": round(float(used / limit * 100), 1) if limit else 0}
    return {"mode": "live" if lim.live_mode else "paper", "master_switch": lim.master_switch,
            "halted": loss_today >= lim.max_daily_loss,
            "gauges": [gauge("Open positions", len(st.open_symbols), lim.max_positions, "count"),
                       gauge("Trades today", st.trades_today, lim.max_trades_per_day, "count"),
                       gauge("Loss today", loss_today, lim.max_daily_loss, "₹"),
                       gauge("Money in positions", st.exposure, lim.capital, "₹"),
                       gauge("Loss if every stop hits", st.open_risk, lim.max_daily_loss, "₹")],
            "fixed_rules": {"min_stop_pct": float(MIN_STOP_PCT), "max_stop_pct": float(MAX_STOP_PCT), "min_reward_risk": float(MIN_REWARD_RISK)}}


@router.post("/risk/check")
def check(c: CheckIn, u=Depends(current_user), db: Session = Depends(get_db)):
    res = evaluate(limits_of(_rs(db, u)), state_of(db, u.id), c.symbol, c.entry, c.stop_loss, c.target, "paper")
    return {"approved": res.approved, "qty": res.qty, "risk_amount": float(res.risk_amount), "value": float(res.value), "checks": res.checks}
