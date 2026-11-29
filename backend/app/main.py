from decimal import Decimal
from typing import Annotated
from fastapi import FastAPI, Depends, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from .db import Base, engine, get_db
from .models import User, RiskSettings, Position, Trade, BotLog
from .security import pwd, make_token, current_user
from .paper import open_paper, close_paper, PositionGone, RiskReject
from .price_guard import PriceGuardError, check_near_market, latest_price
from .market_data import fetch_many, status as market_status, MarketDataError
from .market_routes import router as market_router
from .strategy_routes import router as strategy_router
from .reset_routes import router as reset_router
from .backtest_routes import router as backtest_router
from .risk_routes import router as risk_router
from .exit_routes import router as exit_router
from .plan_routes import router as plan_router
from .explain_routes import router as explain_router
from .groww_routes import router as groww_router, client as groww_client
from .throttle import Throttle, norm_email
from .config import settings

Base.metadata.create_all(engine)  # swap for Alembic migrations before Phase 9
app = FastAPI(title="TradeNova")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173"], allow_methods=["*"], allow_headers=["*"])
if len(settings.secret_key) < 32:
    print("WARNING: SECRET_KEY in backend/.env is shorter than 32 characters. Anyone who guesses it could forge logins. Replace it with a long random value.")

@app.middleware("http")
async def security_headers(request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-store"          # account data must never sit in a browser cache
    return r

login_throttle = Throttle(max_fails=5, window_s=900, lock_s=300)
DUMMY_HASH = pwd.hash("not-a-real-password")
app.include_router(market_router)
app.include_router(strategy_router)
app.include_router(reset_router)
app.include_router(backtest_router)
app.include_router(risk_router)
app.include_router(exit_router)
app.include_router(plan_router)
app.include_router(explain_router)
app.include_router(groww_router)

class Creds(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(min_length=10, max_length=200)
PRICE = dict(gt=0, lt=10_000_000)
class OrderIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9&\-]+$")
    entry: Decimal = Field(**PRICE); stop_loss: Decimal = Field(**PRICE); target: Decimal = Field(**PRICE)
class CloseIn(BaseModel):
    exit_price: Annotated[Decimal, Field(**PRICE)] | None = None    # blank = close at the latest market price

def rs_of(db, u):
    return db.get(RiskSettings, u.id)

@app.post("/auth/register")
def register(c: Creds, db: Session = Depends(get_db)):
    try: email = norm_email(c.email)
    except ValueError as e: raise HTTPException(422, str(e))
    if db.scalar(select(User).where(func.lower(User.email) == email)): raise HTTPException(409, "Email already registered")
    u = User(email=email, password_hash=pwd.hash(c.password)); db.add(u); db.flush()
    db.add(RiskSettings(user_id=u.id)); db.commit()
    return {"token": make_token(u.id)}

@app.post("/auth/login")
def login(f: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    key = f.username.strip().lower()[:255]
    wait = login_throttle.wait(key)
    if wait: raise HTTPException(429, f"Too many wrong attempts. Try again in {max(1, wait // 60 + (1 if wait % 60 else 0))} minute(s).")
    u = db.scalar(select(User).where(func.lower(User.email) == key))
    good = pwd.verify(f.password, u.password_hash if u else DUMMY_HASH)     # same work whether or not the account exists
    if not u or not good:
        login_throttle.fail(key)
        raise HTTPException(401, "Wrong email or password")
    login_throttle.ok(key)
    return {"access_token": make_token(u.id), "token_type": "bearer"}

@app.get("/dashboard")
def dashboard(u=Depends(current_user), db: Session = Depends(get_db)):
    rs = rs_of(db, u)
    pos = db.scalars(select(Position).where(Position.user_id == u.id)).all()
    realized = db.scalar(select(func.coalesce(func.sum(Trade.pnl), 0)).where(Trade.user_id == u.id))
    invested = sum(p.entry * p.qty for p in pos)
    data = fetch_many(sorted({p.symbol for p in pos})) if pos else {}
    price = {s: (None if isinstance(d, MarketDataError) else Decimal(str(d["close"].iloc[-1]))) for s, d in data.items()}
    # Unrealized P&L only when every open position has a real price; otherwise None (never estimated).
    unrealized = sum(((price[p.symbol] - p.entry) * p.qty for p in pos), Decimal(0)) if pos and all(price.get(p.symbol) is not None for p in pos) else (Decimal(0) if not pos else None)
    return {"mode": "live" if rs.live_mode else "paper", "master_switch": rs.master_switch,
            "capital": rs.capital, "invested": invested, "available": rs.capital + realized - invested,
            "realized_pnl": realized, "unrealized_pnl": unrealized,
            "market_data": market_status(), "broker": "Connected" if groww_client.status()["state"] == "connected" else "Not Connected",
            "positions": [{"id": p.id, "symbol": p.symbol, "qty": p.qty, "entry": p.entry, "stop_loss": p.stop_loss, "target": p.target,
                           "price": price.get(p.symbol), "pnl": None if price.get(p.symbol) is None else (price[p.symbol] - p.entry) * p.qty} for p in pos]}

@app.post("/paper/orders")
def place(o: OrderIn, u=Depends(current_user), db: Session = Depends(get_db)):
    try: check_near_market(o.entry, latest_price(o.symbol.strip().upper()), "Entry price")   # paper fills must be near a real price
    except PriceGuardError as e: raise HTTPException(422, str(e))
    try: p = open_paper(db, u.id, rs_of(db, u), o.symbol, o.entry, o.stop_loss, o.target)
    except RiskReject as e: raise HTTPException(422, str(e))
    return {"id": p.id, "qty": p.qty}

@app.post("/paper/positions/{pid}/close")
def close(pid: int, c: CloseIn, u=Depends(current_user), db: Session = Depends(get_db)):
    p = db.get(Position, pid)
    if not p or p.user_id != u.id: raise HTTPException(404, "Position not found")
    market = latest_price(p.symbol)
    try: price = check_near_market(c.exit_price if c.exit_price is not None else market, market, "Exit price")
    except PriceGuardError as e: raise HTTPException(422, str(e))
    try: return {"pnl": close_paper(db, u.id, pid, price).pnl}
    except PositionGone: raise HTTPException(409, "This position was already closed")

@app.get("/trades")
def trades(u=Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Trade).where(Trade.user_id == u.id).order_by(Trade.id.desc()).limit(200)).all()

@app.get("/logs")
def logs(u=Depends(current_user), db: Session = Depends(get_db)):
    return db.scalars(select(BotLog).where(BotLog.user_id == u.id).order_by(BotLog.id.desc()).limit(200)).all()


class SettingsIn(BaseModel):
    capital: Decimal = Field(gt=0, le=100_000_000)
    risk_per_trade_pct: Decimal = Field(gt=0, le=5)
    max_positions: int = Field(ge=1, le=50)
    max_trades_per_day: int = Field(ge=1, le=200)
    max_daily_loss: Decimal = Field(gt=0)
    max_order_value: Decimal = Field(gt=0)

SETTING_KEYS = list(SettingsIn.model_fields)

@app.get("/settings")
def get_settings(u=Depends(current_user), db: Session = Depends(get_db)):
    rs = rs_of(db, u)
    return {k: getattr(rs, k) for k in SETTING_KEYS}

@app.put("/settings")
def put_settings(c: SettingsIn, u=Depends(current_user), db: Session = Depends(get_db)):
    if c.max_order_value > c.capital: raise HTTPException(422, "Max order value cannot exceed capital")
    if c.max_daily_loss > c.capital: raise HTTPException(422, "Max daily loss cannot exceed capital")
    rs = rs_of(db, u)
    old = {k: float(getattr(rs, k)) for k in SETTING_KEYS}
    for k in SETTING_KEYS: setattr(rs, k, getattr(c, k))
    db.add(BotLog(user_id=u.id, event="settings_changed", detail={"old": old, "new": {k: float(getattr(c, k)) for k in SETTING_KEYS}}))
    db.commit()
    return {"ok": True}

@app.post("/bot/stop")  # emergency stop: master switch and live mode forced OFF
def emergency_stop(u=Depends(current_user), db: Session = Depends(get_db)):
    rs = rs_of(db, u); rs.master_switch = False; rs.live_mode = False
    db.add(BotLog(user_id=u.id, event="emergency_stop", detail={})); db.commit()
    return {"ok": True}
