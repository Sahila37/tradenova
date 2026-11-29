"""Groww endpoints (Phase 6): read-only. Nothing here can place, change or cancel an order."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .config import settings
from .db import get_db
from .groww import Groww, GrowwError
from .models import BotLog
from .security import current_user

router = APIRouter()
client = Groww(settings.groww_api_key, settings.groww_api_secret)   # one shared client: it caches the daily token in memory


@router.get("/broker/status")
def status(u=Depends(current_user)):
    return {**client.status(), "broker": "Groww", "access": "read-only"}


@router.get("/broker/portfolio")
def portfolio(u=Depends(current_user), db: Session = Depends(get_db)):
    """Signs in if needed and reads your Groww balance, holdings and today's positions."""
    if not client.configured:
        raise HTTPException(503, "Not Connected: no Groww API key saved yet. Run setup_groww.ps1 and restart TradeNova.")
    try:
        out = {"margin": client.margin(), "holdings": client.holdings(), "positions": client.positions()}
    except GrowwError as e:
        db.add(BotLog(user_id=u.id, event="broker_sync_failed", detail={"reason": str(e)})); db.commit()
        raise HTTPException(502, str(e))
    db.add(BotLog(user_id=u.id, event="broker_sync", detail={"holdings": len(out["holdings"]), "positions": len(out["positions"])})); db.commit()
    return {**client.status(), "access": "read-only", **out}
