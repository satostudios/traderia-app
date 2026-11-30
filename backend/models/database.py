"""
Modelos de banco de dados SQLAlchemy para o Traderia.
"""

from datetime import datetime
from typing import Any, Dict, List

from sqlalchemy import String, DateTime, Float, Integer, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB

class Base(DeclarativeBase):
    pass

class DailyReport(Base):
    __tablename__ = "daily_reports"

    id:           Mapped[int]            = mapped_column(primary_key=True)
    pipeline_id:  Mapped[str]            = mapped_column(String(20), unique=True, index=True)
    report_date:  Mapped[datetime]       = mapped_column(DateTime(timezone=True), index=True)
    generated_at: Mapped[datetime]       = mapped_column(DateTime(timezone=True))
    report_json:  Mapped[Dict[str, Any]] = mapped_column(JSONB)
    elapsed_sec:  Mapped[float]          = mapped_column(Float, default=0.0)

    best_tips: Mapped[List["BestTip"]] = relationship("BestTip", back_populates="report", cascade="all, delete-orphan")
    ai_responses: Mapped[List["AIResponse"]] = relationship("AIResponse", back_populates="report", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<DailyReport(pipeline_id='{self.pipeline_id}', date='{self.report_date}')>"


class BestTip(Base):
    """One row per recommended stock per market per day."""
    __tablename__ = "best_tips"

    id:             Mapped[int]      = mapped_column(primary_key=True)
    report_id:      Mapped[int]      = mapped_column(ForeignKey("daily_reports.id"), index=True)
    report_date:    Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    market_key:     Mapped[str]      = mapped_column(String(20), index=True)
    flag:           Mapped[str]      = mapped_column(String(10))
    ticker:         Mapped[str]      = mapped_column(String(20), index=True)
    nome:           Mapped[str]      = mapped_column(String(100))
    pais:           Mapped[str]      = mapped_column(String(50))
    setor:          Mapped[str]      = mapped_column(String(100))
    score:          Mapped[int]      = mapped_column(Integer)
    justificativa:  Mapped[str]      = mapped_column(String(600))
    entrada:        Mapped[float]    = mapped_column(Float, nullable=True)
    stop:           Mapped[float]    = mapped_column(Float, nullable=True)
    alvo1:          Mapped[float]    = mapped_column(Float, nullable=True)
    alvo2:          Mapped[float]    = mapped_column(Float, nullable=True)
    risco_retorno:  Mapped[str]      = mapped_column(String(20), nullable=True)
    horizonte:      Mapped[str]      = mapped_column(String(50), nullable=True)
    tendencia_pais: Mapped[str]      = mapped_column(String(20), nullable=True)
    forca_setor:    Mapped[str]      = mapped_column(String(20), nullable=True)
    preco_atual:    Mapped[float]    = mapped_column(Float, nullable=True)
    rsi:            Mapped[float]    = mapped_column(Float, nullable=True)
    atr_pct:        Mapped[float]    = mapped_column(Float, nullable=True)

    report: Mapped["DailyReport"] = relationship("DailyReport", back_populates="best_tips")


class AppUser(Base):
    """Usuário gerenciado pelo admin (login/senha). Senha em bcrypt hash."""
    __tablename__ = "app_users"

    id:            Mapped[int]            = mapped_column(primary_key=True)
    username:      Mapped[str]            = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str]            = mapped_column(String(200))
    is_admin:      Mapped[bool]           = mapped_column(default=False)
    active:        Mapped[bool]           = mapped_column(default=True)
    created_at:    Mapped[datetime]       = mapped_column(DateTime(timezone=True))
    updated_at:    Mapped[datetime]       = mapped_column(DateTime(timezone=True))


class UserAIProvider(Base):
    """IA adicionada pelo usuário no painel ("Minhas IAs").

    A chave da API fica criptografada (Fernet, derivada de SECRET_KEY) e
    nunca é devolvida pela API: só os 4 últimos caracteres.
    """
    __tablename__ = "user_ai_providers"

    id:             Mapped[int]             = mapped_column(primary_key=True)
    name:           Mapped[str]             = mapped_column(String(60))
    provider:       Mapped[str]             = mapped_column(String(30))
    model:          Mapped[str]             = mapped_column(String(120))
    api_key_enc:    Mapped[str]             = mapped_column(String(1000))
    key_last4:      Mapped[str]             = mapped_column(String(4))
    enabled:        Mapped[bool]            = mapped_column(default=True)
    created_at:     Mapped[datetime]        = mapped_column(DateTime(timezone=True))
    last_test_at:   Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_test_ok:   Mapped[bool | None]     = mapped_column(nullable=True)
    last_error:     Mapped[str | None]      = mapped_column(String(300), nullable=True)


class AIResponse(Base):
    """One row per AI provider per pipeline run. Enables per-provider analytics."""
    __tablename__ = "ai_responses"
    __table_args__ = (UniqueConstraint("pipeline_id", "provider", name="uq_ai_response_pipeline_provider"),)

    id:            Mapped[int]            = mapped_column(primary_key=True)
    report_id:     Mapped[int]            = mapped_column(ForeignKey("daily_reports.id"), index=True)
    report_date:   Mapped[datetime]       = mapped_column(DateTime(timezone=True), index=True)
    pipeline_id:   Mapped[str]            = mapped_column(String(20), index=True)

    # AI identification
    provider:      Mapped[str]            = mapped_column(String(80), index=True)
    model:         Mapped[str]            = mapped_column(String(120))
    success:       Mapped[bool]           = mapped_column(default=True)

    # Analysis result
    sentimento_geral:  Mapped[str]        = mapped_column(String(20))
    score_confianca:   Mapped[int]        = mapped_column(Integer)
    resumo_executivo:  Mapped[str]        = mapped_column(String(1000))

    # Full response for debugging and reprocessing
    response_json:     Mapped[Dict[str, Any]] = mapped_column(JSONB)

    # Cost and performance
    prompt_tokens:     Mapped[int]        = mapped_column(Integer, default=0)
    completion_tokens: Mapped[int]        = mapped_column(Integer, default=0)
    cost_usd:          Mapped[float]      = mapped_column(Float, default=0.0)
    latency_ms:        Mapped[int]        = mapped_column(Integer, default=0)

    # Error (when success=False)
    error_message:     Mapped[str]        = mapped_column(String(500), nullable=True)

    report: Mapped["DailyReport"] = relationship("DailyReport", back_populates="ai_responses")


class BacktestSnapshot(Base):
    """
    Cached backtest result per (days, min_score) combination.
    Recomputed once per day when stale.
    """
    __tablename__ = "backtest_snapshots"

    id:          Mapped[int]            = mapped_column(primary_key=True)
    computed_at: Mapped[datetime]       = mapped_column(DateTime(timezone=True), index=True)
    days:        Mapped[int]            = mapped_column(Integer, index=True)
    min_score:   Mapped[int]            = mapped_column(Integer, index=True)
    result_json: Mapped[Dict[str, Any]] = mapped_column(JSONB)


# Tabelas das carteiras comparativas (registradas no mesmo Base para o create_all)
from backend.models import portfolio as _portfolio_models  # noqa: E402,F401
from backend.models import legal as _legal_models  # noqa: E402,F401
