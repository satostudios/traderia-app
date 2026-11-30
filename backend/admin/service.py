"""Serviços administrativos: usuários e visão geral de carteiras."""
from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from backend.api.auth import ADMIN_USER, _load_extra_users, pwd_context
from backend.db.postgres import AsyncSessionLocal
from backend.models.database import AppUser
from backend.models.portfolio import Portfolio
from backend.portfolio import market_data as md
from backend.portfolio import service as pf
from backend.portfolio.num import D, HUNDRED, ONE, ZERO, s as dec_str

log = logging.getLogger(__name__)

COUNTRY_INDEX = {
    "BR": {"ticker": "^BVSP", "nome": "Ibovespa", "pais": "Brasil"},
    "US": {"ticker": "^GSPC", "nome": "S&P 500", "pais": "EUA"},
}


def _now():
    return datetime.now(UTC)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


async def list_users() -> list[dict]:
    async with AsyncSessionLocal() as s:
        rows = (await s.execute(select(AppUser).order_by(AppUser.username))).scalars().all()
    return [
        {
            "id": u.id,
            "username": u.username,
            "is_admin": u.is_admin,
            "active": u.active,
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "updated_at": u.updated_at.isoformat() if u.updated_at else None,
        }
        for u in rows
    ]


async def get_user_by_username(username: str) -> AppUser | None:
    async with AsyncSessionLocal() as s:
        return (await s.execute(select(AppUser).where(AppUser.username == username))).scalar_one_or_none()


async def create_user(username: str, password: str, is_admin: bool = False, active: bool = True) -> dict:
    username = username.strip()
    if not username:
        raise ValueError("Usuário é obrigatório")
    if len(password) < 4:
        raise ValueError("Senha deve ter pelo menos 4 caracteres")
    async with AsyncSessionLocal() as s, s.begin():
        exists = (await s.execute(select(AppUser).where(AppUser.username == username))).scalar_one_or_none()
        if exists:
            raise ValueError("Usuário já existe")
        now = _now()
        u = AppUser(username=username, password_hash=hash_password(password), is_admin=is_admin, active=active,
                    created_at=now, updated_at=now)
        s.add(u)
        await s.flush()
        return {"id": u.id, "username": u.username, "is_admin": u.is_admin, "active": u.active}


async def set_password(username: str, password: str) -> None:
    if len(password) < 4:
        raise ValueError("Senha deve ter pelo menos 4 caracteres")
    async with AsyncSessionLocal() as s, s.begin():
        u = (await s.execute(select(AppUser).where(AppUser.username == username))).scalar_one_or_none()
        if not u:
            raise ValueError("Usuário não encontrado")
        u.password_hash = hash_password(password)
        u.updated_at = _now()


async def set_user_flags(username: str, *, is_admin: bool | None = None, active: bool | None = None) -> dict:
    async with AsyncSessionLocal() as s, s.begin():
        u = (await s.execute(select(AppUser).where(AppUser.username == username))).scalar_one_or_none()
        if not u:
            raise ValueError("Usuário não encontrado")
        if is_admin is not None:
            u.is_admin = is_admin
        if active is not None:
            u.active = active
        u.updated_at = _now()
        return {"id": u.id, "username": u.username, "is_admin": u.is_admin, "active": u.active}


async def delete_user(username: str) -> None:
    if username == ADMIN_USER:
        raise ValueError("Não é possível remover o admin principal do .env")
    if username in _load_extra_users():
        # apagar não adiantaria: o usuário do AUTH_USERS continuaria entrando e
        # seria recriado ao subir. Desativado, o registro no banco vale mais que o .env.
        raise ValueError("Este usuário vem do AUTH_USERS do .env. Desative-o no painel ou tire-o do .env.")
    async with AsyncSessionLocal() as s, s.begin():
        u = (await s.execute(select(AppUser).where(AppUser.username == username))).scalar_one_or_none()
        if not u:
            raise ValueError("Usuário não encontrado")
        await s.delete(u)


async def ensure_seed_users(extra_users: dict[str, str]) -> None:
    """Cria usuários do AUTH_USERS no DB se ainda não existirem (bootstrap)."""
    if not extra_users:
        return
    async with AsyncSessionLocal() as s, s.begin():
        for username, password_hash in extra_users.items():
            u = (await s.execute(select(AppUser).where(AppUser.username == username))).scalar_one_or_none()
            if u:
                continue
            now = _now()
            s.add(AppUser(username=username, password_hash=password_hash, is_admin=False, active=True,
                          created_at=now, updated_at=now))


async def _index_return_for(session, ticker: str, start: date, end: date) -> dict:
    return await md.stock_series(session, ticker, start - timedelta(days=10), end)


async def get_portfolio_identity(portfolio_id: int) -> dict:
    """Dono e moeda de uma carteira, para o admin usar o motor com o dono real."""
    async with AsyncSessionLocal() as s:
        row = (await s.execute(
            select(Portfolio.owner, Portfolio.currency).where(Portfolio.id == portfolio_id)
        )).first()
    if row is None:
        raise LookupError("Carteira não encontrada")
    return {"owner": row[0], "moeda": row[1]}


async def portfolio_monte_carlo(portfolio_id: int, **params) -> dict:
    """Monte Carlo da carteira de qualquer usuário, usando o dono real no motor."""
    ident = await get_portfolio_identity(portfolio_id)
    return await pf.monte_carlo(ident["owner"], portfolio_id, **params)


async def portfolio_comparison(portfolio_id: int, period: str = "1A") -> dict:
    """Série Base 100 da carteira vs. índice do país da carteira.

    Reaproveita `pf.compare` (que continua filtrando pelo dono) e troca a
    referência quando a carteira está em USD (S&P 500 em vez de Ibovespa).
    """
    ident = await get_portfolio_identity(portfolio_id)
    result = await pf.compare(ident["owner"], [portfolio_id], period, ["ibovespa"])
    if result.get("estado") != "ok" or ident["moeda"] != "US":
        return result

    a = date.fromisoformat(result["periodo"]["inicio"])
    b = date.fromisoformat(result["periodo"]["fim"])
    idx = COUNTRY_INDEX["US"]
    async with AsyncSessionLocal() as ms, ms.begin():
        r = await _index_return_for(ms, idx["ticker"], a, b)
    px = sorted((d, v) for d, v in (r.get("px") or {}).items()
                if a <= d <= b and v is not None)
    if len(px) >= 2 and px[0][1] > 0:
        base = px[0][1]
        result["referencias"] = [{
            "id": "sp500", "nome": idx["nome"], "tipo": "referencia", "pais": idx["pais"],
            "base100": [{"data": d.isoformat(), "valor": dec_str(v / base * HUNDRED)} for d, v in px],
            "fonte": r.get("fonte"), "erro": r.get("erro"),
            "aviso": "Índice de preço (sem proventos).",
        }]
    else:
        result["referencias"] = [{
            "id": "sp500", "nome": idx["nome"], "tipo": "referencia", "pais": idx["pais"],
            "base100": [], "erro": r.get("erro") or "sem cotações no período",
        }]
    return result


async def portfolio_chat_context(portfolio_id: int) -> dict:
    """Dados agregados de uma carteira para o prompt do chatbot (sem ledger bruto)."""
    overview = await portfolio_admin_overview(portfolio_id)
    rows = overview.get("carteiras") or []
    if not rows:
        raise LookupError("Carteira não encontrada")
    row = rows[0]
    if row.get("estado") != "ok":
        raise LookupError(row.get("mensagem") or row.get("erro") or "carteira sem dados para análise")
    return row


async def portfolio_admin_overview(portfolio_id: int | None = None) -> dict:
    """Visão geral admin: carteiras de todos os usuários com lucro e índice do país."""
    async with AsyncSessionLocal() as s:
        stmt = (select(Portfolio)
                .options(selectinload(Portfolio.allocations), selectinload(Portfolio.trades))
                .order_by(Portfolio.owner, Portfolio.name))
        if portfolio_id is not None:
            stmt = stmt.where(Portfolio.id == portfolio_id)
        portfolios = (await s.execute(stmt)).scalars().all()

    end = date.today()
    rows = []
    idx_cache: dict[tuple, dict] = {}

    for p in portfolios:
        base = {
            "portfolio_id": p.id,
            "owner": p.owner,
            "nome": p.name,
            "modo": p.mode,
            "moeda": p.currency,
            "inicio": p.start_date.isoformat() if p.start_date else None,
        }
        try:
            summary = await pf.portfolio_summary(p.owner, p.id, end)
        except Exception as e:
            rows.append({**base, "estado": "erro", "erro": str(e)})
            continue

        if summary.get("estado") != "ok":
            rows.append({**base, "estado": summary.get("estado"), "mensagem": summary.get("mensagem"), "avisos": summary.get("avisos", [])})
            continue

        patrimonio = D(summary.get("patrimonio") or 0)
        aportes = D(summary.get("aportes") or 0) + D(summary.get("aporte_automatico") or 0)
        retiradas = D(summary.get("retiradas") or 0)
        proventos = D(summary.get("proventos") or 0)
        investido_liquido = aportes - retiradas
        lucro_valor = patrimonio - investido_liquido
        lucro_pct = (lucro_valor / investido_liquido * HUNDRED) if investido_liquido > 0 else None

        idx_info = COUNTRY_INDEX.get(p.currency, COUNTRY_INDEX["BR"])
        # "serie" na simulação é o tipo de preço (pxadj/tr), não os pontos.
        serie = summary.get("simulacao", {}).get("valores") or summary.get("serie") or []
        start = None
        for pt in serie:
            if pt.get("valor") is not None:
                start = date.fromisoformat(pt["data"])
                break
        if not start:
            start = p.start_date or (end - timedelta(days=365))

        bench = {"ticker": idx_info["ticker"], "nome": idx_info["nome"], "pais": idx_info["pais"], "retorno_pct": None, "alpha_pct": None, "erro": None}
        try:
            async with AsyncSessionLocal() as ms, ms.begin():
                cache_key = (idx_info["ticker"], start, end)
                if cache_key not in idx_cache:
                    idx_cache[cache_key] = await _index_return_for(ms, idx_info["ticker"], start, end)
                r = idx_cache[cache_key]
            px = r.get("pxadj") or r.get("px") or {}
            pts = sorted((d, v) for d, v in px.items() if start <= d <= end and v is not None)
            if len(pts) >= 2 and D(pts[0][1]) > 0:
                bench_ret = D(pts[-1][1]) / D(pts[0][1]) - ONE
                bench["retorno_pct"] = dec_str(bench_ret * HUNDRED)
                port_ret = None
                mr = summary.get("metricas", {}).get("retorno")
                if mr is not None:
                    port_ret = D(mr)
                elif lucro_pct is not None:
                    port_ret = lucro_pct / HUNDRED
                if port_ret is not None:
                    bench["alpha_pct"] = dec_str((port_ret - bench_ret) * HUNDRED)
            if r.get("erro"):
                bench["erro"] = r["erro"]
        except Exception as e:
            bench["erro"] = str(e)

        rows.append({
            **base,
            "estado": "ok",
            "patrimonio": dec_str(patrimonio),
            "investido_liquido": dec_str(investido_liquido),
            "aportes": dec_str(aportes),
            "retiradas": dec_str(retiradas),
            "proventos": dec_str(proventos),
            "lucro_valor": dec_str(lucro_valor),
            "lucro_pct": dec_str(lucro_pct) if lucro_pct is not None else None,
            "retorno_periodo_pct": summary.get("metricas", {}).get("retorno"),
            "max_drawdown_pct": summary.get("metricas", {}).get("max_drawdown"),
            "sharpe": summary.get("metricas", {}).get("sharpe"),
            "benchmark": bench,
            "avisos": summary.get("avisos", []),
        })

    return {"as_of": end.isoformat(), "carteiras": rows}
