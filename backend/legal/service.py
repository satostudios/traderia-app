"""Direitos do titular (LGPD art. 18) e aceite dos documentos.

- Aceite: guarda usuário + documento + versão + data. Mudou a versão, pede de novo.
- Acesso e portabilidade (art. 18, II e V): exporta em JSON tudo o que o sistema
  guarda ligado ao usuário.
- Eliminação (art. 18, VI): apaga carteiras, registros, IAs cadastradas,
  histórico e aceites. Ficam só os registros de acesso do servidor (IP, data e
  hora do login), guardados por obrigação legal (Marco Civil, art. 15).
- Retenção: o histórico de alterações das carteiras é apagado depois de
  AUDIT_RETENTION_DAYS (padrão 5 anos), por uma tarefa diária.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import selectinload

from backend.config import settings
from backend.models.database import UserAIProvider
from backend.models.legal import LegalAcceptance
from backend.models.portfolio import (
    CdbApplication, CorporateAction, Instrument, Portfolio, PortfolioAudit, SavingsAccount,
)
from backend.portfolio.service import row_dict, session_factory

log = logging.getLogger("traderia.lgpd")

# Mude a versão sempre que o texto mudar de forma relevante: todos aceitam de novo.
VERSIONS = {"termos": "2026-11-29", "privacidade": "2026-11-29"}
DELETE_PHRASE = "EXCLUIR MEUS DADOS"


class LegalError(ValueError):
    pass


def public_info() -> dict:
    """Quem opera o site e as versões vigentes. Sem dados = 'não informado' na tela."""
    return {
        "controlador": settings.legal_controller_name or None,
        "documento": settings.legal_controller_document or None,
        "email": settings.legal_contact_email or None,
        "encarregado": settings.legal_dpo_name or None,
        "email_encarregado": settings.legal_dpo_email or settings.legal_contact_email or None,
        "cidade": settings.legal_city or None,
        "versoes": VERSIONS,
        "retencao_historico_dias": settings.audit_retention_days,
    }


async def status(owner: str) -> dict:
    async with session_factory()() as s:
        rows = (await s.execute(select(LegalAcceptance).where(LegalAcceptance.owner == owner))).scalars().all()
    done = {(r.document, r.version): r.accepted_at for r in rows}
    pend = [d for d, v in VERSIONS.items() if (d, v) not in done]
    return {"versoes": VERSIONS, "pendentes": pend, "aceito": not pend,
            "aceites": [{"documento": r.document, "versao": r.version, "em": r.accepted_at.isoformat()} for r in rows]}


async def accept(owner: str, versions: dict) -> dict:
    for doc, ver in VERSIONS.items():
        if versions.get(doc) != ver:
            raise LegalError(f"versão de '{doc}' desatualizada; recarregue a página")
    now = datetime.now(UTC)
    async with session_factory()() as s, s.begin():
        for doc, ver in VERSIONS.items():
            exists = (await s.execute(select(LegalAcceptance).where(
                LegalAcceptance.owner == owner, LegalAcceptance.document == doc, LegalAcceptance.version == ver))).scalar_one_or_none()
            if not exists:
                s.add(LegalAcceptance(owner=owner, document=doc, version=ver, accepted_at=now))
    return await status(owner)


def _ai_view(r: UserAIProvider) -> dict:
    # nunca devolve a chave: só os 4 últimos caracteres
    return {"id": r.id, "nome": r.name, "provedor": r.provider, "modelo": r.model, "chave_final": r.key_last4,
            "ativa": r.enabled, "criada_em": r.created_at.isoformat() if r.created_at else None}


def _owns_ai_providers(owner: str) -> bool:
    """A tabela de IAs é da conta única (admin). Outros usuários não têm IAs próprias."""
    from backend.api.auth import ADMIN_USER
    return owner == ADMIN_USER


async def export_data(owner: str) -> dict:
    async with session_factory()() as s:
        ports = (await s.execute(select(Portfolio).where(Portfolio.owner == owner).options(
            selectinload(Portfolio.savings).selectinload(SavingsAccount.movements),
            selectinload(Portfolio.cdbs).selectinload(CdbApplication.redemptions)))).scalars().all()
        carteiras = []
        for p in ports:
            carteiras.append({
                **row_dict(p),
                "pesos": [row_dict(x) for x in p.allocations],
                "operacoes": [row_dict(x) for x in p.trades],
                "proventos": [row_dict(x) for x in p.incomes],
                "aportes_retiradas": [row_dict(x) for x in p.cash_flows],
                "liquidacoes_fracoes": [row_dict(x) for x in p.settlements],
                "poupancas": [{**row_dict(a), "movimentos": [row_dict(m) for m in a.movements]} for a in p.savings],
                "cdbs": [{**row_dict(c), "resgates": [row_dict(r) for r in c.redemptions]} for c in p.cdbs],
            })
        inst = (await s.execute(select(Instrument).where(Instrument.owner == owner))).scalars().all()
        evs = (await s.execute(select(CorporateAction).where(CorporateAction.owner == owner))).scalars().all()
        aud = (await s.execute(select(PortfolioAudit).where(PortfolioAudit.owner == owner)
                               .order_by(PortfolioAudit.id))).scalars().all()
        acc = (await s.execute(select(LegalAcceptance).where(LegalAcceptance.owner == owner))).scalars().all()
        ais = (await s.execute(select(UserAIProvider))).scalars().all() if _owns_ai_providers(owner) else []
    log.warning("LGPD event=EXPORT user=%s", owner)
    return {
        "gerado_em": datetime.now(UTC).isoformat(),
        "usuario": owner,
        "sobre": "Cópia dos dados ligados à sua conta (LGPD art. 18, II e V). Valores monetários em texto decimal.",
        "carteiras": carteiras,
        "ativos_cadastrados": [row_dict(x) for x in inst],
        "eventos_societarios": [row_dict(x) for x in evs],
        "historico_alteracoes": [row_dict(x) for x in aud],
        "aceites": [row_dict(x) for x in acc],
        "ias_cadastradas": [_ai_view(x) for x in ais],
        "nao_incluido": [
            "Registros de acesso do servidor (IP, data e hora de login), guardados por obrigação legal (Marco Civil, art. 15).",
            "Cotações e taxas oficiais em cache: são dados públicos de mercado, não dados pessoais.",
            "A chave das IAs cadastradas: fica criptografada e nunca é exportada.",
        ],
    }


async def delete_all(owner: str, phrase: str) -> dict:
    if (phrase or "").strip().upper() != DELETE_PHRASE:
        raise LegalError(f'para confirmar, digite exatamente "{DELETE_PHRASE}"')
    counts = {}
    async with session_factory()() as s, s.begin():
        ports = (await s.execute(select(Portfolio).where(Portfolio.owner == owner).options(
            selectinload(Portfolio.savings).selectinload(SavingsAccount.movements),
            selectinload(Portfolio.cdbs).selectinload(CdbApplication.redemptions)))).scalars().all()
        counts["carteiras"] = len(ports)
        for p in ports:
            for a in p.savings:
                for m in a.movements:
                    await s.delete(m)
            for c in p.cdbs:
                for r in c.redemptions:
                    await s.delete(r)
            await s.delete(p)
        await s.flush()
        # eventos referenciam ativos: apagar eventos antes dos ativos
        counts["eventos"] = (await s.execute(delete(CorporateAction).where(CorporateAction.owner == owner))).rowcount
        counts["ativos"] = (await s.execute(delete(Instrument).where(Instrument.owner == owner))).rowcount
        counts["historico"] = (await s.execute(delete(PortfolioAudit).where(PortfolioAudit.owner == owner))).rowcount
        counts["aceites"] = (await s.execute(delete(LegalAcceptance).where(LegalAcceptance.owner == owner))).rowcount
        if _owns_ai_providers(owner):
            counts["ias"] = (await s.execute(delete(UserAIProvider))).rowcount
    log.warning("LGPD event=DELETE_ALL user=%s counts=%s", owner, counts)
    return {"apagado": counts,
            "mantido": "Registros de acesso do servidor, pelo prazo legal (Marco Civil, art. 15)."}


async def purge_old_audit(days: int | None = None) -> int:
    """Apaga o histórico de alterações mais antigo que o prazo de retenção."""
    days = days or settings.audit_retention_days
    cut = datetime.now(UTC) - timedelta(days=days)
    async with session_factory()() as s, s.begin():
        n = (await s.execute(delete(PortfolioAudit).where(PortfolioAudit.at < cut))).rowcount
    if n:
        log.info("LGPD retenção: %s registro(s) de histórico apagados (mais de %s dias)", n, days)
    return n or 0
