"""Exit Planner endpoint. It only works out numbers (stop, target, risk, reward:risk); it never places anything."""
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .exit_plan import PlanError, plan_exit
from .indicators import atr
from .market_data import MarketDataError, completed_only, fetch_history
from .security import current_user

router = APIRouter()

Price = Annotated[Decimal, Field(gt=0, lt=10_000_000)]


class ExitIn(BaseModel):
    symbol: str | None = Field(default=None, max_length=32, pattern=r"^[A-Za-z0-9&\-]+$")   # only the ATR stop needs it
    entry: Price
    stop_rule: Literal["or-mid", "or-low", "price", "pct", "atr"] = "or-mid"
    stop_value: Price | None = None            # price, percent or ATR multiple, depending on stop_rule
    or_high: Price | None = None               # opening-range high and low (for the or-mid and or-low stops)
    or_low: Price | None = None
    target_rule: Literal["r", "price"] = "r"
    target_value: Price = Decimal(2)           # the R multiple (2 = 2R) or a target price


def daily_atr(symbol: str) -> Decimal:
    """ATR(14) on finished daily bars, in rupees. Never estimated: no data means no ATR stop."""
    try:
        d = completed_only(fetch_history(symbol.strip().upper()))
    except MarketDataError:
        raise HTTPException(503, f"No price history for {symbol.upper()} right now, so an ATR stop cannot be worked out. Try again in a minute, or use another stop.")
    a = atr(d, 14).dropna()
    if a.empty:
        raise HTTPException(422, "Not enough price history to work out ATR for this stock. Use another stop.")
    return Decimal(str(round(float(a.iloc[-1]), 2)))


@router.post("/plan/exit")   # POST because it takes options; it changes nothing and stores nothing
def plan_exit_route(b: ExitIn, u=Depends(current_user)):
    atr_value = None
    if b.stop_rule == "atr":
        if not b.symbol:
            raise HTTPException(422, "An ATR stop needs the stock symbol.")
        atr_value = daily_atr(b.symbol)
    try:
        plan = plan_exit(b.entry, b.stop_rule, b.stop_value, b.or_high, b.or_low, atr_value, b.target_rule, b.target_value)
    except PlanError as e:
        raise HTTPException(422, str(e))
    out = plan.to_dict()
    if atr_value is not None:
        out["atr"] = float(atr_value)
    return out
