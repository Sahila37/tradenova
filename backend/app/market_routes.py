import re
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from .db import get_db
from .dip import DipConfig, VERSION as DIP_VERSION, make_decide, market_ok_for
from .indicators import add_indicators, snapshot_row
from .market_data import SOURCE, MarketDataError, completed_only, fetch_history, fetch_many, status
from .models import WatchlistItem
from .security import current_user
from .strategy import analyze
from .universe import PRESETS
from .strategy_routes import ensure_version, load_cfg, record_signal

router = APIRouter()
SYM = re.compile(r"^[A-Z0-9&\-.^]{1,20}$")
MAX_WATCHLIST = 50


class SymbolIn(BaseModel):
    symbol: str


def symbols_of(db: Session, uid: int) -> list[str]:
    return list(db.scalars(select(WatchlistItem.symbol).where(WatchlistItem.user_id == uid).order_by(WatchlistItem.symbol)))


@router.get("/watchlist")
def get_watchlist(u=Depends(current_user), db: Session = Depends(get_db)):
    return {"symbols": symbols_of(db, u.id)}


@router.post("/watchlist")
def add_symbol(s: SymbolIn, u=Depends(current_user), db: Session = Depends(get_db)):
    sym = s.symbol.strip().upper()
    if not SYM.match(sym):
        raise HTTPException(422, "Symbol may only contain letters, digits and & - . ^ (max 20 characters)")
    cur = symbols_of(db, u.id)
    if sym in cur:
        raise HTTPException(409, f"{sym} is already in your watchlist")
    if len(cur) >= MAX_WATCHLIST:
        raise HTTPException(422, f"Watchlist is limited to {MAX_WATCHLIST} symbols")
    db.add(WatchlistItem(user_id=u.id, symbol=sym))
    db.commit()
    return {"symbols": symbols_of(db, u.id)}


class PresetIn(BaseModel):
    name: str


@router.post("/watchlist/preset")
def add_preset(b: PresetIn, u=Depends(current_user), db: Session = Depends(get_db)):
    lst = PRESETS.get(b.name.strip().lower())
    if lst is None:
        raise HTTPException(422, "Unknown list")
    cur = set(symbols_of(db, u.id))
    room = MAX_WATCHLIST - len(cur)
    new = [s for s in lst if s not in cur][:max(room, 0)]
    for s in new:
        db.add(WatchlistItem(user_id=u.id, symbol=s))
    db.commit()
    return {"symbols": symbols_of(db, u.id), "added": len(new), "skipped_full": len([s for s in lst if s not in cur]) - len(new)}


@router.delete("/watchlist/{symbol}")
def remove_symbol(symbol: str, u=Depends(current_user), db: Session = Depends(get_db)):
    for it in db.scalars(select(WatchlistItem).where(WatchlistItem.user_id == u.id, WatchlistItem.symbol == symbol.upper())):
        db.delete(it)
    db.commit()
    return {"symbols": symbols_of(db, u.id)}


@router.post("/scanner")  # POST because a scan records signals in the audit trail
def scanner(u=Depends(current_user), db: Session = Depends(get_db)):
    cfg = load_cfg(db, u.id)
    ensure_version(db, cfg)
    syms = symbols_of(db, u.id)
    data = fetch_many(syms, completed=True) if syms else {}      # finished days only: see market_data.completed_only
    rows = []
    try:                                   # the dip strategy's market filter: is the Nifty 50 above its own 200-day average?
        nifty = completed_only(fetch_history("^NSEI"))["close"]
        nc = nifty.dropna()
        dip_market = {"ok": bool(nc.iloc[-1] > nc.rolling(200).mean().iloc[-1]), "error": None}
    except Exception as e:
        nifty, dip_market = None, {"ok": None, "error": f"Nifty index data unavailable ({e})"}
    dip_cfg = DipConfig()
    for s in syms:
        d = data[s]
        if isinstance(d, MarketDataError):
            rows.append({"symbol": s, "error": str(d)})
            continue
        try:
            r = {"symbol": s, "as_of": str(d.index[-1].date()), "error": None, **analyze(d, cfg)}
            r["dip"] = None
            if nifty is not None:
                ind = add_indicators(d)
                i = len(d) - 1
                x = make_decide(ind, dip_cfg, market_ok_for(d.index, nifty))(i, snapshot_row(ind.iloc[i], i + 1))
                r["dip"] = {"action": x["action"], "stop_loss": x["stop_loss"], "target": x["target"], "version": DIP_VERSION,
                            "risk_reward": dip_cfg.rr_target if x["action"] == "BUY" else None}
        except Exception as e:  # one bad symbol must not break the whole scan
            rows.append({"symbol": s, "error": f"Could not analyze ({type(e).__name__})"})
            continue
        rows.append(r)
        if r["action"] in ("BUY", "SELL"):
            record_signal(db, u.id, s, r)
    db.commit()
    return {"source": SOURCE, "status": status(), "rows": rows, "dip_market": dip_market}
