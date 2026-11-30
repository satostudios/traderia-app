"""Tabelas das carteiras comparativas.

Posições, preço médio e patrimônio NÃO são gravados: são derivados do ledger
(operações, eventos, proventos, fluxos) a cada consulta. Tipos genéricos
(JSON, Numeric) para funcionar no Postgres e no SQLite dos testes.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.models.database import Base

MONEY = Numeric(28, 10)
RATE = Numeric(24, 12)


class Portfolio(Base):
    __tablename__ = "portfolios"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String(80), index=True)
    name: Mapped[str] = mapped_column(String(80))
    mode: Mapped[str] = mapped_column(String(12))            # "registro" | "simulada"
    currency: Mapped[str] = mapped_column(String(3), default="BRL")
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    settings: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    allocations = relationship("PortfolioAllocation", cascade="all, delete-orphan", lazy="selectin")
    trades = relationship("EquityTransaction", cascade="all, delete-orphan", lazy="selectin")
    incomes = relationship("IncomeEvent", cascade="all, delete-orphan", lazy="selectin")
    cash_flows = relationship("CashFlow", cascade="all, delete-orphan", lazy="selectin")
    savings = relationship("SavingsAccount", cascade="all, delete-orphan", lazy="selectin")
    cdbs = relationship("CdbApplication", cascade="all, delete-orphan", lazy="selectin")
    settlements = relationship("FractionSettlementRow", cascade="all, delete-orphan", lazy="selectin")


class Instrument(Base):
    """Ação cadastrada pelo usuário. Ticker base (ex.: PETR4); o fracionário (PETR4F) aponta para cá."""
    __tablename__ = "pf_instruments"
    __table_args__ = (UniqueConstraint("owner", "ticker"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String(80), index=True)
    ticker: Mapped[str] = mapped_column(String(16))
    name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    exchange: Mapped[str] = mapped_column(String(16), default="B3")
    currency: Mapped[str] = mapped_column(String(3), default="BRL")
    sector: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lot_history: Mapped[list] = mapped_column(JSON, default=list)   # [{"since","size","source"}]
    status: Mapped[str] = mapped_column(String(20), default="ativo")
    source: Mapped[str] = mapped_column(String(40), default="yfinance")


class EquityTransaction(Base):
    __tablename__ = "pf_equity_transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("pf_instruments.id"), index=True)
    date: Mapped[date] = mapped_column(Date)
    side: Mapped[str] = mapped_column(String(6))             # "compra" | "venda"
    quantity: Mapped[int] = mapped_column(Integer)           # sempre em ações
    price: Mapped[Decimal] = mapped_column(MONEY)
    costs: Mapped[Decimal] = mapped_column(MONEY, default=0)
    market: Mapped[str] = mapped_column(String(12), default="padrao")
    trade_ticker: Mapped[str] = mapped_column(String(16))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CorporateAction(Base):
    __tablename__ = "pf_corporate_actions"
    __table_args__ = (UniqueConstraint("owner", "instrument_id", "external_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String(80), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("pf_instruments.id"), index=True)
    external_id: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20))            # "desdobramento" | "grupamento"
    date: Mapped[date] = mapped_column(Date)
    new_shares: Mapped[int] = mapped_column(Integer)
    old_shares: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(12), default="a_confirmar")
    fraction_policy: Mapped[str | None] = mapped_column(String(200), nullable=True)
    new_lot_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class FractionSettlementRow(Base):
    __tablename__ = "pf_fraction_settlements"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), index=True)
    corporate_action_id: Mapped[int] = mapped_column(ForeignKey("pf_corporate_actions.id"))
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(MONEY)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class IncomeEvent(Base):
    __tablename__ = "pf_income_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), index=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("pf_instruments.id"))
    kind: Mapped[str] = mapped_column(String(12))            # "dividendo" | "jcp"
    record_date: Mapped[date] = mapped_column(Date)          # data-com
    pay_date: Mapped[date] = mapped_column(Date)
    per_share: Mapped[Decimal] = mapped_column(MONEY)
    eligible_qty: Mapped[int | None] = mapped_column(Integer, nullable=True)
    net_amount: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    source: Mapped[str] = mapped_column(String(200), default="informado pelo usuário")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class CashFlow(Base):
    __tablename__ = "pf_cash_flows"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))            # "aporte" | "retirada"
    amount: Mapped[Decimal] = mapped_column(MONEY)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)


class SavingsAccount(Base):
    __tablename__ = "pf_savings_accounts"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(80))
    institution: Mapped[str | None] = mapped_column(String(80), nullable=True)
    regime: Mapped[str] = mapped_column(String(20), default="atual")
    withdraw_policy: Mapped[str] = mapped_column(String(20), default="mais_recente")

    movements = relationship("SavingsMovement", cascade="all, delete-orphan", lazy="selectin")


class SavingsMovement(Base):
    __tablename__ = "pf_savings_movements"

    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("pf_savings_accounts.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))            # "aporte" | "resgate"
    amount: Mapped[Decimal] = mapped_column(MONEY)
    anniversary_day: Mapped[int | None] = mapped_column(Integer, nullable=True)   # saldo importado


class CdbApplication(Base):
    __tablename__ = "pf_cdb_applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), index=True)
    issuer: Mapped[str] = mapped_column(String(80))
    label: Mapped[str | None] = mapped_column(String(80), nullable=True)
    date: Mapped[date] = mapped_column(Date)
    principal: Mapped[Decimal] = mapped_column(MONEY)
    rate_type: Mapped[str] = mapped_column(String(8))        # "pre" | "pos_cdi"
    rate: Mapped[Decimal] = mapped_column(RATE)
    maturity: Mapped[date] = mapped_column(Date)
    grace_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    liquidity: Mapped[str] = mapped_column(String(12), default="vencimento")
    day_count: Mapped[str] = mapped_column(String(6), default="du252")
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    redemptions = relationship("CdbRedemption", cascade="all, delete-orphan", lazy="selectin")


class CdbRedemption(Base):
    __tablename__ = "pf_cdb_redemptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    cdb_id: Mapped[int] = mapped_column(ForeignKey("pf_cdb_applications.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(MONEY)


class PortfolioAllocation(Base):
    """Pesos da carteira simulada. kind: acao | cdb_pre | cdb_pos | poupanca | caixa."""
    __tablename__ = "pf_allocations"

    id: Mapped[int] = mapped_column(primary_key=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("portfolios.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(10))
    ticker: Mapped[str | None] = mapped_column(String(16), nullable=True)
    rate: Mapped[Decimal | None] = mapped_column(RATE, nullable=True)
    weight: Mapped[Decimal] = mapped_column(RATE)


class PortfolioAudit(Base):
    __tablename__ = "pf_audit"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String(80), index=True)
    portfolio_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    action: Mapped[str] = mapped_column(String(12))          # criar | alterar | excluir
    before: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    after: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class MarketSeriesPoint(Base):
    """Cache de séries de mercado (BCB e cotações). code: "sgs:12", "px:PETR4"..."""
    __tablename__ = "pf_market_series"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    date: Mapped[date] = mapped_column(Date, primary_key=True)
    value: Mapped[Decimal] = mapped_column(Numeric(30, 12))
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(80))
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


PORTFOLIO_TABLES = [m.__table__ for m in (
    Portfolio, Instrument, EquityTransaction, CorporateAction, FractionSettlementRow, IncomeEvent, CashFlow,
    SavingsAccount, SavingsMovement, CdbApplication, CdbRedemption, PortfolioAllocation, PortfolioAudit,
    MarketSeriesPoint,
)]
