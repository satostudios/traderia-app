"""Aceite dos Termos de Uso e ciência da Política de Privacidade (LGPD art. 8º e 9º).

Guarda só o mínimo para provar o aceite: usuário, documento, versão e data.
Não guarda IP nem navegador.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.models.database import Base


class LegalAcceptance(Base):
    __tablename__ = "legal_acceptances"
    __table_args__ = (UniqueConstraint("owner", "document", "version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner: Mapped[str] = mapped_column(String(80), index=True)
    document: Mapped[str] = mapped_column(String(20))     # "termos" | "privacidade"
    version: Mapped[str] = mapped_column(String(20))
    accepted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


LEGAL_TABLES = [LegalAcceptance.__table__]
