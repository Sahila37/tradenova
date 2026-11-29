from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from .db import get_db
from .models import BotLog, Signal, StrategySettings, StrategyVersion
from .security import current_user
from .strategy import StrategyConfig, version_of

router = APIRouter()


def load_cfg(db: Session, uid: int) -> StrategyConfig:
    row = db.get(StrategySettings, uid)
    try:
        return StrategyConfig.from_dict(row.params if row else {}, strict=False)
    except ValueError:  # stored values no longer valid: fall back to defaults rather than break scanning
        return StrategyConfig()


def ensure_version(db: Session, cfg: StrategyConfig) -> str:
    """Record each distinct parameter set once, so every signal's version can be traced back to its exact settings."""
    name = version_of(cfg)
    if not db.scalar(select(StrategyVersion.id).where(StrategyVersion.name == name)):
        db.add(StrategyVersion(name=name, params=cfg.to_dict()))
        try:
            db.commit()
        except IntegrityError:  # another request recorded it first
            db.rollback()
    return name


def _dec(x):
    return None if x is None else Decimal(str(x))


def record_signal(db: Session, uid: int, symbol: str, r: dict) -> bool:
    """Audit trail: store every BUY/SELL once per symbol, strategy version and price bar (re-scanning the
    same bar does not create duplicates). Caller commits."""
    last = db.scalars(select(Signal).where(Signal.user_id == uid, Signal.symbol == symbol, Signal.strategy_version == r["version"])
                      .order_by(Signal.id.desc()).limit(1)).first()
    if last and last.action == r["action"] and (last.indicators or {}).get("as_of") == r["as_of"]:
        return False
    keys = ("price", "trend", "rsi", "macd", "macd_signal", "macd_hist", "volume", "avg_volume", "volume_spike",
            "sma20", "sma50", "sma200", "atr", "buy_score", "sell_score", "strength", "risk_reward", "as_of")
    detail = {k: r.get(k) for k in keys}
    detail["reasons"] = [x["text"] for x in r["reasons"] if x["ok"]]
    detail["against"] = [x["text"] for x in r["reasons"] if not x["ok"]] + r["against"]
    db.add(Signal(user_id=uid, symbol=symbol, strategy_version=r["version"], action=r["action"], confidence=r["confidence"],
                  indicators=detail, entry=_dec(r["entry"]), stop_loss=_dec(r["stop_loss"]), target=_dec(r["target"])))
    return True


def state(cfg: StrategyConfig) -> dict:
    return {"params": cfg.to_dict(), "version": version_of(cfg), "defaults": StrategyConfig().to_dict()}


@router.get("/strategy")
def get_strategy(u=Depends(current_user), db: Session = Depends(get_db)):
    return state(load_cfg(db, u.id))


@router.put("/strategy")
def put_strategy(body: dict, u=Depends(current_user), db: Session = Depends(get_db)):
    try:
        new = StrategyConfig.from_dict(body, strict=True)
    except ValueError as e:
        raise HTTPException(422, str(e))
    old = load_cfg(db, u.id)
    row = db.get(StrategySettings, u.id)
    if row:
        row.params = new.to_dict()
    else:
        db.add(StrategySettings(user_id=u.id, params=new.to_dict()))
    db.add(BotLog(user_id=u.id, event="strategy_changed", detail={"old": old.to_dict(), "new": new.to_dict(),
                                                                  "version": version_of(new)}))
    db.commit()
    ensure_version(db, new)
    return state(new)


@router.get("/signals")
def list_signals(u=Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Signal).where(Signal.user_id == u.id).order_by(Signal.id.desc()).limit(50)).all()
    return [{"id": s.id, "at": s.at.isoformat() if s.at else None, "symbol": s.symbol, "version": s.strategy_version,
             "action": s.action, "confidence": s.confidence, "entry": s.entry, "stop_loss": s.stop_loss, "target": s.target,
             "as_of": (s.indicators or {}).get("as_of")} for s in rows]
