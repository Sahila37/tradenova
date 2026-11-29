from datetime import datetime
from decimal import Decimal
from sqlalchemy import String, Numeric, Boolean, ForeignKey, DateTime, Integer, JSON, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base
M = lambda: Numeric(18, 4)

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

class RiskSettings(Base):  # safe defaults: everything off
    __tablename__ = "risk_settings"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    capital: Mapped[Decimal] = mapped_column(M(), default=100000)
    risk_per_trade_pct: Mapped[Decimal] = mapped_column(M(), default=1)
    max_positions: Mapped[int] = mapped_column(default=5)
    max_trades_per_day: Mapped[int] = mapped_column(default=10)
    max_daily_loss: Mapped[Decimal] = mapped_column(M(), default=3000)
    max_order_value: Mapped[Decimal] = mapped_column(M(), default=25000)
    master_switch: Mapped[bool] = mapped_column(Boolean, default=False)
    live_mode: Mapped[bool] = mapped_column(Boolean, default=False)

class Position(Base):
    __tablename__ = "positions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32))
    qty: Mapped[int]
    entry: Mapped[Decimal] = mapped_column(M())
    stop_loss: Mapped[Decimal] = mapped_column(M())
    target: Mapped[Decimal] = mapped_column(M())
    strategy_version: Mapped[str] = mapped_column(String(16), default="manual")
    mode: Mapped[str] = mapped_column(String(8), default="paper")
    opened_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

class Trade(Base):  # closed trades = audit record
    __tablename__ = "trades"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32))
    qty: Mapped[int]
    entry: Mapped[Decimal] = mapped_column(M())
    exit: Mapped[Decimal] = mapped_column(M())
    pnl: Mapped[Decimal] = mapped_column(M())
    strategy_version: Mapped[str] = mapped_column(String(16))
    mode: Mapped[str] = mapped_column(String(8))
    closed_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

class BotLog(Base):
    __tablename__ = "bot_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    event: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class WatchlistItem(Base):
    __tablename__ = "watchlist_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32))

class StrategyVersion(Base):
    __tablename__ = "strategy_versions"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(16), unique=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

class StrategySettings(Base):  # each user's current strategy parameters (empty = defaults)
    __tablename__ = "strategy_settings"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)

class Signal(Base):  # audit trail for every signal (filled from Phase 3)
    __tablename__ = "signals"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    symbol: Mapped[str] = mapped_column(String(32))
    strategy_version: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(8))
    confidence: Mapped[int]
    indicators: Mapped[dict] = mapped_column(JSON, default=dict)
    entry: Mapped[Decimal] = mapped_column(M(), nullable=True)
    stop_loss: Mapped[Decimal] = mapped_column(M(), nullable=True)
    target: Mapped[Decimal] = mapped_column(M(), nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

class Order(Base):  # order request / broker response / final status
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    signal_id: Mapped[int] = mapped_column(ForeignKey("signals.id"), nullable=True)
    symbol: Mapped[str] = mapped_column(String(32))
    side: Mapped[str] = mapped_column(String(4))
    qty: Mapped[int]
    mode: Mapped[str] = mapped_column(String(8), default="paper")
    request: Mapped[dict] = mapped_column(JSON, default=dict)
    broker_response: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="created")
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

class Alert(Base):
    __tablename__ = "alerts"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    message: Mapped[str] = mapped_column(String(255))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PasswordReset(Base):  # one-time email codes; only a hash of the code is stored
    __tablename__ = "password_resets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    code_hash: Mapped[str] = mapped_column(String(255))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class BacktestRun(Base):  # saved backtest results, so a past run can be reopened and compared (newest 30 per user are kept)
    __tablename__ = "backtest_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime)
    strategy_version: Mapped[str] = mapped_column(String(16))
    period: Mapped[str] = mapped_column(String(8))
    symbols: Mapped[list] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
