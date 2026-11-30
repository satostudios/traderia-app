"""Controle do banco reserva: quais arquivos já foram carregados e o que entrou."""
from datetime import datetime
from typing import Any, Dict

from sqlalchemy import JSON, DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.database import Base


class ReserveImport(Base):
    """Uma linha por arquivo carregado. Guarda os pipeline_ids inseridos para
    permitir desfazer exatamente o que entrou, sem tocar nas análises locais."""

    __tablename__ = "reserve_imports"

    tag:          Mapped[str]            = mapped_column(String(40), primary_key=True)
    file_sha256:  Mapped[str]            = mapped_column(String(64))
    imported_at:  Mapped[datetime]       = mapped_column(DateTime(timezone=True))
    summary:      Mapped[Dict[str, Any]] = mapped_column(JSON)


RESERVE_TABLES = [ReserveImport.__table__]
