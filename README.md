# TradeNova (Phase 1: UI + DB + auth + paper trading)
Frontend -> FastAPI -> Strategy Engine -> Risk Engine -> Broker Adapter (Phases 3-7; adapter isolated, disabled).
Phase 1 is paper-only. No market data is fabricated: prices come from the user (manual quote) until Phase 2.

## Run
See setup.ps1 / run.ps1 (Windows one-click setup)

## Layout
backend/app/{config,db,models,security,paper,main}.py  -> later: strategy/, risk/, broker/, market_data/, backtest/, scheduler/, notify/
