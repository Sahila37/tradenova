from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from .backtest import BtParams, aggregate, run, verdict
from .db import get_db
from .dip import DipConfig, VERSION as DIP_VERSION, make_decide, market_ok_for
from .market_data import SOURCE, MarketDataError, fetch_history, fetch_many
from .market_routes import SYM, symbols_of
from .universe import NIFTY_NEXT50
from .models import RiskSettings
from .security import current_user
from .indicators import add_indicators
from .strategy import StrategyConfig, analyze, version_of
from .strategy_routes import load_cfg

router = APIRouter()
MAX_SYMBOLS = 50
PERIODS = ("2y", "5y", "10y")


class BacktestIn(BaseModel):
    symbols: list[str] | None = None   # default: the whole watchlist
    period: str = "5y"
    cost_pct: float = 0.15
    slippage_pct: float = 0.05


def combine(rows: list[dict]) -> dict:
    t = [x for r in rows if "result" in r for x in r["result"]["trades"]]
    pnls = [x["pnl"] for x in t]
    wins, gl = [x for x in pnls if x > 0], -sum(x for x in pnls if x <= 0)
    return {"symbols_tested": sum(1 for r in rows if "result" in r), "trades": len(t), "wins": len(wins),
            "win_rate": round(100 * len(wins) / len(t), 1) if t else None, "total_pnl": round(sum(pnls), 2),
            "profit_factor": round(sum(wins) / gl, 2) if gl > 0 else None,
            "buy_hold_pnl": round(sum(r["result"]["metrics"]["buy_hold_pnl"] or 0 for r in rows if "result" in r), 2)}


@router.post("/backtest")  # POST: it takes options and does real work, but it changes nothing and stores nothing
def backtest(b: BacktestIn, u=Depends(current_user), db: Session = Depends(get_db)):
    if b.period not in PERIODS:
        raise HTTPException(422, "Period must be 2y, 5y or 10y")
    syms = [s.strip().upper() for s in (b.symbols if b.symbols is not None else symbols_of(db, u.id))]
    syms = list(dict.fromkeys(syms))
    if not syms:
        raise HTTPException(422, "Add symbols to your watchlist first")
    if len(syms) > MAX_SYMBOLS:
        raise HTTPException(422, f"Backtest up to {MAX_SYMBOLS} symbols at a time")
    if any(not SYM.match(s) for s in syms):
        raise HTTPException(422, "A symbol contains characters that are not allowed")
    rs = db.get(RiskSettings, u.id)
    cfg = load_cfg(db, u.id)
    try:
        bp = BtParams(capital=float(rs.capital), risk_pct=float(rs.risk_per_trade_pct), max_order_value=float(rs.max_order_value),
                      cost_pct=b.cost_pct, slippage_pct=b.slippage_pct)
        bp.validate()
    except ValueError as e:
        raise HTTPException(422, str(e))
    data = fetch_many(syms, period=b.period, completed=True)
    rows = []
    for s in syms:
        d = data[s]
        if isinstance(d, MarketDataError):
            rows.append({"symbol": s, "error": str(d)}); continue
        try:
            res = run(d, cfg, bp)
            t = analyze(d, cfg)
            today = {k: t.get(k) for k in ("action", "confidence", "strength", "entry", "stop_loss", "target", "risk_reward", "price", "as_of")}
            today["as_of"] = str(d.index[-1].date())
            rows.append({"symbol": s, "result": res, "verdict": verdict(res["metrics"], res["halves"]), "today": today})
        except ValueError as e:
            rows.append({"symbol": s, "error": str(e)})
        except Exception as e:  # one bad symbol must not break the whole run
            rows.append({"symbol": s, "error": f"Could not backtest ({type(e).__name__})"})
    return {"source": SOURCE, "version": version_of(cfg), "period": b.period, "strategy": cfg.to_dict(),
            "assumptions": {"capital": bp.capital, "risk_pct": bp.risk_pct, "max_order_value": bp.max_order_value,
                            "cost_pct": bp.cost_pct, "slippage_pct": bp.slippage_pct},
            "rows": rows, "combined": combine(rows),
            "shortlist": [r["symbol"] for r in rows if "result" in r and r["verdict"]["label"] == "Candidate" and r["today"]["action"] == "BUY"]}


VARIANTS = (
    ("Current rules", {}),
    ("Trend filter on", {"require_trend": 1}),
    ("Stricter: confidence 75", {"min_confidence": 75}),
    ("Wider stop (3x ATR)", {"atr_stop_mult": 3}),
    ("Trend filter + confidence 75", {"require_trend": 1, "min_confidence": 75}),
)


def _variant_cfg(base: StrategyConfig, ov: dict) -> StrategyConfig:
    d = {**base.to_dict(), **ov}
    d["strong_confidence"] = max(d["strong_confidence"], d["min_confidence"])
    return StrategyConfig.from_dict(d)


@router.post("/backtest/compare")
def compare(b: BacktestIn, u=Depends(current_user), db: Session = Depends(get_db)):
    """Runs a few rule variants over the same stocks and shows older-60% vs newer-40% results side by side.
    Nothing is saved or changed: it only reports."""
    if b.period not in PERIODS:
        raise HTTPException(422, "Period must be 2y, 5y or 10y")
    syms = list(dict.fromkeys(s.strip().upper() for s in (b.symbols if b.symbols is not None else symbols_of(db, u.id))))
    if not syms:
        raise HTTPException(422, "Add symbols to your watchlist first")
    if len(syms) > MAX_SYMBOLS or any(not SYM.match(s) for s in syms):
        raise HTTPException(422, f"Use up to {MAX_SYMBOLS} valid symbols")
    rs = db.get(RiskSettings, u.id)
    base = load_cfg(db, u.id)
    try:
        bp = BtParams(capital=float(rs.capital), risk_pct=float(rs.risk_per_trade_pct), max_order_value=float(rs.max_order_value),
                      cost_pct=b.cost_pct, slippage_pct=b.slippage_pct)
        bp.validate()
        cfgs = [(name, ov, _variant_cfg(base, ov)) for name, ov in VARIANTS]
    except ValueError as e:
        raise HTTPException(422, str(e))
    data = fetch_many(syms, period=b.period, completed=True)
    inds = {}
    for s in syms:
        if not isinstance(data[s], MarketDataError):
            try:
                inds[s] = add_indicators(data[s])
            except Exception:
                pass
    plans = [(name, ov, version_of(cfg), (lambda s, cfg=cfg: run(data[s], cfg, bp, ind=inds[s]))) for name, ov, cfg in cfgs]
    dip_cfg = DipConfig()
    try:                                   # the dip strategy needs the Nifty 50 index for its market filter; never silently skipped
        nifty = fetch_history("^NSEI", period=b.period)["close"]
        plans.append(("NEW: Buy the dip in strong stocks (fixed rules)", {"strategy": "dip"}, DIP_VERSION,
                      lambda s: run(data[s], StrategyConfig(), bp, ind=inds[s],
                                    decide=make_decide(inds[s], dip_cfg, market_ok_for(data[s].index, nifty)))))
        dip_error = None
    except MarketDataError as e:
        dip_error = f"Could not test the dip strategy: Nifty index data unavailable ({e})"
    out = [{"name": name, "changes": ov, "version": version, **aggregate(inds, runner)} for name, ov, version, runner in plans]
    if dip_error:
        out.append({"name": "NEW: Buy the dip in strong stocks (fixed rules)", "error": dip_error})
    return {"source": SOURCE, "period": b.period, "symbols": len(syms), "variants": out,
            "assumptions": {"capital": bp.capital, "risk_pct": bp.risk_pct, "max_order_value": bp.max_order_value,
                            "cost_pct": bp.cost_pct, "slippage_pct": bp.slippage_pct}}


HARSH_COST, HARSH_SLIP = 0.30, 0.15     # about double a typical retail cost, to see if the profit survives a worse case


@router.post("/backtest/stress")
def stress(b: BacktestIn, u=Depends(current_user), db: Session = Depends(get_db)):
    """Runs the 'buy the dip' rules, UNCHANGED, through harder situations: another set of stocks, a longer history and
    higher costs. Reports only. A rule set that was only lucky on one setup usually fails here."""
    syms = list(dict.fromkeys(s.strip().upper() for s in (b.symbols if b.symbols is not None else symbols_of(db, u.id))))
    if not syms:
        raise HTTPException(422, "Add symbols to your watchlist first")
    if len(syms) > MAX_SYMBOLS or any(not SYM.match(s) for s in syms):
        raise HTTPException(422, f"Use up to {MAX_SYMBOLS} valid symbols")
    rs = db.get(RiskSettings, u.id)
    try:
        base = BtParams(capital=float(rs.capital), risk_pct=float(rs.risk_per_trade_pct), max_order_value=float(rs.max_order_value),
                        cost_pct=b.cost_pct, slippage_pct=b.slippage_pct)
        harsh = BtParams(**{**base.__dict__, "cost_pct": max(HARSH_COST, b.cost_pct), "slippage_pct": max(HARSH_SLIP, b.slippage_pct)})
        base.validate(); harsh.validate()
    except ValueError as e:
        raise HTTPException(422, str(e))
    cfg, plain = DipConfig(), StrategyConfig()
    cache: dict = {}

    def dataset(symbols, period):
        key = (tuple(symbols), period)
        if key not in cache:
            data = fetch_many(list(symbols), period=period, completed=True)
            ok = {}
            for s in symbols:
                if not isinstance(data[s], MarketDataError):
                    try:
                        ok[s] = (data[s], add_indicators(data[s]))
                    except Exception:
                        pass
            cache[key] = (ok, len(symbols) - len(ok))
        return cache[key]

    scenarios = [("Your stocks, 5 years, your costs", syms, "5y", base),
                 ("Your stocks, 5 years, HIGHER costs", syms, "5y", harsh),
                 ("Your stocks, 10 years, your costs", syms, "10y", base),
                 ("Nifty Next 50 (other stocks), 5 years, your costs", list(NIFTY_NEXT50), "5y", base),
                 ("Nifty Next 50 (other stocks), 5 years, HIGHER costs", list(NIFTY_NEXT50), "5y", harsh)]
    out, nifties = [], {}
    for name, symbols, period, bp in scenarios:
        try:
            if period not in nifties:
                nifties[period] = fetch_history("^NSEI", period=period)["close"]
            ok, missing = dataset(symbols, period)
            if not ok:
                raise MarketDataError("no price data came back")
            nifty = nifties[period]
            runner = lambda s, ok=ok, nifty=nifty, bp=bp: run(ok[s][0], plain, bp, ind=ok[s][1],
                                                              decide=make_decide(ok[s][1], cfg, market_ok_for(ok[s][0].index, nifty)))
            res = aggregate(ok, runner)
            res["missing_symbols"] = missing
            res["holds_up"] = res["older"]["pnl"] > 0 and res["newer"]["pnl"] > 0 and res["older"]["trades"] >= 5 and res["newer"]["trades"] >= 5   # a couple of lucky trades is not "holding up"
            out.append({"name": name, "cost_pct": bp.cost_pct, "slippage_pct": bp.slippage_pct, "period": period, **res})
        except MarketDataError as e:
            out.append({"name": name, "error": f"Could not run this scenario: {e}"})
    held = sum(1 for o in out if o.get("holds_up"))
    ran = sum(1 for o in out if "error" not in o)
    return {"source": SOURCE, "strategy": DIP_VERSION, "scenarios": out, "held": held, "ran": ran,
            "note": "Both stock lists are today's index members, so stocks that fell out of the index are missing. That bias is reduced, not removed."}
