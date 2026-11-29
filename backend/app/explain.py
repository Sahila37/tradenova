"""Plain-words explanations of a signal (Phase 8). Everything here is deterministic Python. The optional AI helper
(ai.py) may only REWORD the facts built here; it never decides anything, never places trades and never changes a
setting. guard() checks the AI's wording against the facts and throws it away if it adds numbers or makes promises."""
import json
import re

FORBIDDEN = ("guarantee", "will rise", "will fall", "will go up", "will go down", "risk-free", "risk free", "certain to",
             "sure to", "can't lose", "cannot lose", "you should buy", "you should sell", "i recommend", "must buy", "must sell")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def facts_for_signal(symbol: str, r: dict) -> dict:
    """The exact facts behind one signal, taken from the strategy's own output (never from anywhere else)."""
    return {"symbol": symbol.upper(), "as_of": r.get("as_of"), "strategy": r.get("version"), "action": r["action"],
            "strength": r.get("strength"), "confidence": r.get("confidence"), "minimum_confidence_to_act": None,
            "price": r.get("price"), "entry": r.get("entry"), "stop_loss": r.get("stop_loss"), "target": r.get("target"),
            "reward_to_risk": r.get("risk_reward"),
            "conditions_met": [c["text"] for c in r.get("reasons", []) if c["ok"]],
            "conditions_not_met": [c["text"] for c in r.get("reasons", []) if not c["ok"]],
            "warnings": list(r.get("against", []))}


def template_signal(f: dict) -> str:
    """Fixed-template wording: always available, free, and identical for identical facts."""
    sym, act = f["symbol"], f["action"]
    met, notmet = f["conditions_met"], f["conditions_not_met"]
    total = len(met) + len(notmet)
    if act == "HOLD":
        head = f"{sym}: no trade today. The strategy needs enough conditions to line up in one direction, and they did not (score {f['confidence']})."
    else:
        head = (f"{sym}: the strategy says {act} ({f['strength']}, score {f['confidence']}). "
                f"{len(met)} of {total} conditions agree." if total else f"{sym}: the strategy says {act}.")
    parts = [head]
    if met:
        parts.append("Agreeing: " + "; ".join(met) + ".")
    if notmet:
        parts.append("Not agreeing: " + "; ".join(notmet) + ".")
    if act == "SELL":
        parts.append("TradeNova paper trading is long-only, so a SELL means avoid this stock, or consider exiting if you already hold it. No entry is suggested.")
    elif act == "BUY" and f.get("entry") is not None:
        parts.append(f"Plan if you take it: enter near {f['entry']}, stop-loss {f['stop_loss']}, target {f['target']} (reward is {f['reward_to_risk']} times the risk).")
    if f["warnings"]:
        parts.append("Watch out: " + "; ".join(f["warnings"]) + ".")
    parts.append("This describes what the rules found on past prices. It does not predict what will happen next.")
    return " ".join(parts)


def _numbers(text: str) -> list:
    out = []
    for m in _NUM.findall(text):
        try:
            out.append(float(m.replace(",", "")))
        except ValueError:
            pass
    return out


def _close(a: float, b: float) -> bool:
    tol = 0.051 if abs(b) < 10 else 0.51 if abs(b) < 100 else 0.006 * abs(b)
    return abs(a - b) <= tol


def guard(ai_text: str, facts: dict) -> tuple:
    """(ok, reason). The AI's text passes only if every number in it appears in the facts (small counts up to 10 are
    free) and it makes no promises or personal advice."""
    low = (ai_text or "").lower()
    if not low.strip():
        return False, "empty"
    for w in FORBIDDEN:
        if w in low:
            return False, f"promise or advice: {w!r}"
    allowed = _numbers(json.dumps(facts))
    for n in _numbers(ai_text):
        if n <= 10 and n == int(n):
            continue
        if not any(_close(n, a) for a in allowed):
            return False, f"number not in the facts: {n}"
    return True, ""
