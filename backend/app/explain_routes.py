"""Explanation endpoints. They only describe; nothing here trades or changes any setting."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .ai import Ai, AiError
from .config import settings
from .db import get_db
from .explain import facts_for_signal, guard, template_signal
from .market_data import MarketDataError, completed_only, fetch_history
from .security import current_user
from .strategy import analyze
from .strategy_routes import load_cfg

router = APIRouter()
ai = Ai(settings.anthropic_api_key, settings.anthropic_model)


class ExplainIn(BaseModel):
    symbol: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9&\-]+$")


@router.get("/ai/status")
def ai_status(u=Depends(current_user)):
    return {"configured": ai.configured, "message": "AI wording is on (words only)" if ai.configured else "AI: Not Connected. Fixed templates are used."}


@router.post("/explain/signal")
def explain_signal(b: ExplainIn, u=Depends(current_user), db: Session = Depends(get_db)):
    sym = b.symbol.strip().upper()
    try:
        d = completed_only(fetch_history(sym))
    except MarketDataError as e:
        raise HTTPException(502, str(e))
    r = {"as_of": str(d.index[-1].date()), **analyze(d, load_cfg(db, u.id))}
    facts = facts_for_signal(sym, r)
    facts["minimum_confidence_to_act"] = load_cfg(db, u.id).min_confidence
    template = template_signal(facts)
    out = {"symbol": sym, "text": template, "source": "template", "note": "", "template": template}
    if ai.configured:
        try:
            text = ai.reword(facts)
            ok, why = guard(text, facts)
            if ok:
                out.update(text=text, source="ai")
            else:
                out["note"] = "The AI's wording was rejected by the safety check, so the fixed explanation is shown."
        except AiError as e:
            out["note"] = str(e) + ". The fixed explanation is shown."
    return out
