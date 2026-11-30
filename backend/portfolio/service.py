"""Regras de negócio das carteiras: dono, validação, auditoria, cálculo e comparação.

Toda leitura/escrita filtra pelo dono (o usuário do token). Carteira de outro
usuário responde "não encontrada", sem revelar que existe.
Cada alteração passa pelo motor antes de gravar (ex.: apagar uma compra que
deixaria uma venda posterior a descoberto é recusado).
"""
from __future__ import annotations

import calendar as _cal
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from backend.models.portfolio import (
    CashFlow, CdbApplication, CdbRedemption, CorporateAction, EquityTransaction, FractionSettlementRow,
    IncomeEvent, Instrument, Portfolio, PortfolioAllocation, PortfolioAudit, SavingsAccount, SavingsMovement,
)

from . import market_data as md
from .calendar_br import business_days
from .equity import (
    CorporateEvent, FractionSettlement, LedgerError, Trade, base_ticker, decompose, lot_at, replay,
    to_shares, validate_market,
)
from .fixed_income import Cdb, FixedIncomeError, cdb_value, cdi_index, poupanca_reference, savings_balance
from .metrics import correlation, drawdowns, index_from_returns, summary as metric_summary, twr_returns
from .montecarlo import simulate_monte_carlo
from .num import D, HUNDRED, ONE, ZERO, money, s as dec_str
from .simulation import SimulationError, simulate, validate_weights
from .valuation import Book, CdbSpec, daily_values

_session_factory = None


def session_factory():
    global _session_factory
    if _session_factory is None:
        from backend.db.postgres import AsyncSessionLocal
        _session_factory = AsyncSessionLocal
    return _session_factory


def set_session_factory(f):
    """Usado pelos testes (SQLite em memória)."""
    global _session_factory
    _session_factory = f


class NotFound(LookupError):
    pass


# Janela de datas aceitas (evita cálculos/consultas gigantes com datas absurdas).
MIN_DATE = date(1994, 7, 1)          # início do Real
MAX_MATURITY_YEARS = 30
MAX_EVENT_AHEAD_DAYS = 400           # evento anunciado com data efetiva futura


def check_date(d, label: str, future_days: int = 0) -> None:
    """Recusa datas antes de 01/07/1994 ou depois de hoje (+ margem quando faz sentido)."""
    if d is None:
        return
    limit = date.today() + timedelta(days=future_days)
    if d < MIN_DATE:
        raise Invalid(f"{label}: data anterior a 01/07/1994 não é aceita")
    if d > limit:
        raise Invalid(f"{label}: data muito distante" if future_days else f"{label}: data no futuro não é aceita")


class Invalid(ValueError):
    pass


def _now():
    return datetime.now(UTC)


def _json(v):
    if isinstance(v, Decimal):
        return dec_str(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    if isinstance(v, dict):
        return {k: _json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json(x) for x in v]
    return v


def row_dict(obj) -> dict:
    return {c.key: _json(getattr(obj, c.key)) for c in obj.__table__.columns}


def _audit(s, owner, pid, entity, obj_id, action, before=None, after=None):
    s.add(PortfolioAudit(owner=owner, portfolio_id=pid, entity=entity, entity_id=obj_id, action=action,
                         before=before, after=after, at=_now()))


async def _get_portfolio(s, owner: str, pid: int) -> Portfolio:
    p = (await s.execute(select(Portfolio).where(Portfolio.id == pid, Portfolio.owner == owner)
                         .options(selectinload(Portfolio.savings).selectinload(SavingsAccount.movements),
                                  selectinload(Portfolio.cdbs).selectinload(CdbApplication.redemptions)))).scalar_one_or_none()
    if p is None:
        raise NotFound("carteira não encontrada")
    return p


async def _instruments(s, owner) -> dict[int, Instrument]:
    rows = (await s.execute(select(Instrument).where(Instrument.owner == owner))).scalars().all()
    return {r.id: r for r in rows}


async def _events(s, owner) -> dict[int, list[CorporateAction]]:
    rows = (await s.execute(select(CorporateAction).where(CorporateAction.owner == owner))).scalars().all()
    out: dict[int, list] = {}
    for r in rows:
        out.setdefault(r.instrument_id, []).append(r)
    return out


def _ev(r: CorporateAction) -> CorporateEvent:
    return CorporateEvent(f"{r.instrument_id}:{r.external_id}", r.date, r.kind, r.new_shares, r.old_shares,
                          r.status, r.new_lot_size)


def _tr(r: EquityTransaction) -> Trade:
    return Trade(r.date, r.side, r.quantity, D(r.price), D(r.costs or 0), r.market, r.trade_ticker, r.id, r.id)


# ── carteiras ────────────────────────────────────────────────────────────────

def portfolio_view(p: Portfolio) -> dict:
    return {
        "id": p.id, "nome": p.name, "modo": p.mode, "moeda": p.currency,
        "data_inicial": p.start_date.isoformat() if p.start_date else None,
        "config": p.settings or {},
        "contagem": {"operacoes": len(p.trades), "poupancas": len(p.savings), "cdbs": len(p.cdbs),
                     "pesos": len(p.allocations), "fluxos": len(p.cash_flows), "proventos": len(p.incomes)},
        "atualizada_em": p.updated_at.isoformat() if p.updated_at else None,
    }


async def list_portfolios(owner: str) -> list[dict]:
    async with session_factory()() as s:
        rows = (await s.execute(select(Portfolio).where(Portfolio.owner == owner)
                                .options(selectinload(Portfolio.savings), selectinload(Portfolio.cdbs))
                                .order_by(Portfolio.id))).scalars().all()
        return [portfolio_view(p) for p in rows]


async def get_portfolio(owner: str, pid: int) -> dict:
    async with session_factory()() as s:
        return portfolio_view(await _get_portfolio(s, owner, pid))


async def create_portfolio(owner: str, data: dict) -> dict:
    if data["mode"] not in ("registro", "simulada"):
        raise Invalid("modo deve ser 'registro' ou 'simulada'")
    check_date(data.get("start_date"), "data inicial")
    async with session_factory()() as s, s.begin():
        p = Portfolio(owner=owner, name=data["name"].strip(), mode=data["mode"], currency="BRL",
                      start_date=data.get("start_date"), settings=_json(data.get("settings") or {}),
                      created_at=_now(), updated_at=_now())
        s.add(p)
        await s.flush()
        _audit(s, owner, p.id, "carteira", p.id, "criar", after=row_dict(p))
        await s.flush()
        await s.refresh(p, ["allocations", "trades", "incomes", "cash_flows", "savings", "cdbs", "settlements"])
        return portfolio_view(p)


async def update_portfolio(owner: str, pid: int, data: dict) -> dict:
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        before = row_dict(p)
        if "name" in data and data["name"]:
            p.name = data["name"].strip()
        if "start_date" in data:
            check_date(data["start_date"], "data inicial")
            p.start_date = data["start_date"]
        if "settings" in data and data["settings"] is not None:
            p.settings = {**(p.settings or {}), **_json(data["settings"])}
        p.updated_at = _now()
        _audit(s, owner, pid, "carteira", pid, "alterar", before, row_dict(p))
        return portfolio_view(p)


async def delete_portfolio(owner: str, pid: int) -> None:
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        _audit(s, owner, pid, "carteira", pid, "excluir", before=row_dict(p))
        for acc in p.savings:
            for m in acc.movements:
                await s.delete(m)
        for c in p.cdbs:
            for r in c.redemptions:
                await s.delete(r)
        await s.delete(p)


async def duplicate_portfolio(owner: str, pid: int, name: str | None = None) -> dict:
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        n = Portfolio(owner=owner, name=(name or f"{p.name} (cópia)")[:80], mode=p.mode, currency=p.currency,
                      start_date=p.start_date, settings=dict(p.settings or {}), created_at=_now(), updated_at=_now())
        s.add(n)
        await s.flush()

        def clone(obj, **over):
            data = {c.key: getattr(obj, c.key) for c in obj.__table__.columns if c.key != "id"}
            data.update(over)
            return type(obj)(**data)

        for x in p.allocations:
            s.add(clone(x, portfolio_id=n.id))
        for x in p.trades:
            s.add(clone(x, portfolio_id=n.id, created_at=_now()))
        for x in p.incomes:
            s.add(clone(x, portfolio_id=n.id))
        for x in p.cash_flows:
            s.add(clone(x, portfolio_id=n.id))
        for x in p.settlements:
            s.add(clone(x, portfolio_id=n.id))
        for acc in p.savings:
            na = clone(acc, portfolio_id=n.id)
            s.add(na)
            await s.flush()
            for m in acc.movements:
                s.add(clone(m, account_id=na.id))
        for c in p.cdbs:
            nc = clone(c, portfolio_id=n.id)
            s.add(nc)
            await s.flush()
            for r in c.redemptions:
                s.add(clone(r, cdb_id=nc.id))
        await s.flush()
        _audit(s, owner, n.id, "carteira", n.id, "criar", after={"duplicada_de": pid})
        n = await _get_portfolio(s, owner, n.id)
        return portfolio_view(n)


# ── instrumentos ─────────────────────────────────────────────────────────────

def instrument_view(i: Instrument, on: date | None = None) -> dict:
    lot, src = lot_at(i.lot_history, on)
    return {"id": i.id, "ticker": i.ticker, "nome": i.name, "bolsa": i.exchange, "moeda": i.currency,
            "setor": i.sector, "lote": lot, "lote_origem": src, "historico_lote": i.lot_history or [],
            "situacao": i.status, "fonte": i.source}


async def list_instruments(owner: str) -> list[dict]:
    async with session_factory()() as s:
        return [instrument_view(i) for i in (await _instruments(s, owner)).values()]


async def ensure_instrument(s, owner: str, ticker: str, info: dict | None = None) -> Instrument:
    known = {i.ticker for i in (await _instruments(s, owner)).values()}
    if info and info.get("base"):
        known.add(info["base"])          # base confirmado no provedor (validate_ticker)
    base = base_ticker(ticker, known)
    row =(await s.execute(select(Instrument).where(Instrument.owner == owner, Instrument.ticker == base))).scalar_one_or_none()
    if row:
        return row
    info = info or {}
    row = Instrument(owner=owner, ticker=base, name=info.get("name"), sector=info.get("sector"),
                     currency=info.get("currency") or "BRL", exchange="B3", lot_history=[], status="ativo",
                     source="yfinance")
    s.add(row)
    await s.flush()
    return row


async def validate_ticker(owner: str, ticker: str, around: date) -> dict:
    """Confere o ticker no provedor. ABCD3F só vira ABCD3 se ABCD3 existir lá ou no cadastro."""
    import asyncio
    check_date(around, "data da operação")
    t = (ticker or "").strip().upper().removesuffix(".SA")
    if not t or len(t) > 12 or not t.replace(".", "").isalnum():
        raise Invalid("ticker inválido")
    async with session_factory()() as s, s.begin():
        known = {i.ticker for i in (await _instruments(s, owner)).values()}
        if t in known or (t.endswith("F") and t[:-1] in known):
            return {"base": t[:-1] if t not in known else t}
        candidates = [t[:-1], t] if t.endswith("F") and len(t) > 5 else [t]
        last_err = None
        for cand in candidates:
            r = await md.stock_series(s, cand, around - timedelta(days=10), around + timedelta(days=3))
            if r["px"]:
                info = {}
                try:
                    info = await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(None, md.instrument_info, cand), 8)
                except Exception:
                    pass
                return {**info, "base": cand}
            last_err = r["erro"]
    if last_err and "não tem cotações" in last_err:
        raise Invalid(f"ticker {t} não encontrado no provedor de cotações")
    raise Invalid(last_err or f"sem cotações para {t} perto de {around.isoformat()}")


async def update_instrument(owner: str, iid: int, data: dict) -> dict:
    async with session_factory()() as s, s.begin():
        i = (await s.execute(select(Instrument).where(Instrument.id == iid, Instrument.owner == owner))).scalar_one_or_none()
        if not i:
            raise NotFound("ativo não encontrado")
        before = row_dict(i)
        if data.get("lot_history") is not None:
            hist = []
            for h in data["lot_history"]:
                size = int(h["size"])
                if size < 1:
                    raise Invalid("lote deve ser >= 1")
                hist.append({"since": str(h["since"]), "size": size, "source": h.get("source") or "informado pelo usuário"})
            i.lot_history = hist
        for k in ("name", "sector", "status"):
            if data.get(k) is not None:
                setattr(i, k, data[k])
        _audit(s, owner, None, "ativo", iid, "alterar", before, row_dict(i))
        return instrument_view(i)


# ── validação do ledger ──────────────────────────────────────────────────────

async def _check_ledgers(s, owner: str, instrument_ids: set[int] | None = None):
    """Revalida todas as posições afetadas (todas as carteiras do dono)."""
    trades = (await s.execute(select(EquityTransaction).join(Portfolio, Portfolio.id == EquityTransaction.portfolio_id)
                              .where(Portfolio.owner == owner))).scalars().all()
    evs = await _events(s, owner)
    sts = (await s.execute(select(FractionSettlementRow).join(Portfolio, Portfolio.id == FractionSettlementRow.portfolio_id)
                           .where(Portfolio.owner == owner))).scalars().all()
    ca_by_id = {e.id: e for lst in evs.values() for e in lst}
    groups: dict[tuple[int, int], list] = {}
    for t in trades:
        if instrument_ids and t.instrument_id not in instrument_ids:
            continue
        groups.setdefault((t.portfolio_id, t.instrument_id), []).append(_tr(t))
    for (pid, iid), tl in groups.items():
        st = [FractionSettlement(f"{iid}:{ca_by_id[x.corporate_action_id].external_id}", x.date, D(x.amount))
              for x in sts if x.portfolio_id == pid and x.corporate_action_id in ca_by_id
              and ca_by_id[x.corporate_action_id].instrument_id == iid]
        try:
            replay(tl, [_ev(e) for e in evs.get(iid, [])], st)
        except LedgerError as e:
            raise Invalid(str(e))


# ── operações com ações ──────────────────────────────────────────────────────

def _trade_view(t: EquityTransaction, inst: Instrument | None) -> dict:
    return {"id": t.id, "data": t.date.isoformat(), "tipo": t.side, "quantidade": t.quantity, "preco": dec_str(D(t.price)),
            "custos": dec_str(D(t.costs or 0)), "mercado": t.market, "ticker_negociado": t.trade_ticker,
            "ticker": inst.ticker if inst else None, "instrument_id": t.instrument_id, "obs": t.notes,
            "total": money(t.quantity * D(t.price) + (D(t.costs or 0) if t.side == "compra" else -D(t.costs or 0)))}


async def add_trade(owner: str, pid: int, data: dict, info: dict | None = None) -> dict:
    check_date(data["date"], "data da operação")
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        if p.mode != "registro":
            raise Invalid("operações só em carteira de registro")
        inst = await ensure_instrument(s, owner, data["ticker"], info)
        lot, _ = lot_at(inst.lot_history, data["date"])
        try:
            shares = to_shares(int(data["quantity"]), data.get("unit", "acoes"), lot)
            validate_market(shares, lot, data.get("market", "padrao"))
        except LedgerError as e:
            raise Invalid(str(e))
        if D(data["price"]) <= 0 or D(data.get("costs") or 0) < 0:
            raise Invalid("preço deve ser positivo e custos não negativos")
        t = EquityTransaction(portfolio_id=pid, instrument_id=inst.id, date=data["date"], side=data["side"],
                              quantity=shares, price=D(data["price"]), costs=D(data.get("costs") or 0),
                              market=data.get("market", "padrao"), trade_ticker=data["ticker"].strip().upper(),
                              notes=data.get("notes"), created_at=_now())
        s.add(t)
        await s.flush()
        await _check_ledgers(s, owner, {inst.id})
        _audit(s, owner, pid, "operacao", t.id, "criar", after=row_dict(t))
        p.updated_at = _now()
        return _trade_view(t, inst)


async def update_trade(owner: str, pid: int, tid: int, data: dict) -> dict:
    check_date(data.get("date"), "data da operação")
    async with session_factory()() as s, s.begin():
        await _get_portfolio(s, owner, pid)
        t = (await s.execute(select(EquityTransaction).where(EquityTransaction.id == tid,
                                                             EquityTransaction.portfolio_id == pid))).scalar_one_or_none()
        if not t:
            raise NotFound("operação não encontrada")
        inst = await s.get(Instrument, t.instrument_id)
        before = row_dict(t)
        for k, col in (("date", "date"), ("side", "side"), ("market", "market"), ("notes", "notes")):
            if data.get(k) is not None:
                setattr(t, col, data[k])
        if data.get("price") is not None:
            t.price = D(data["price"])
        if data.get("costs") is not None:
            t.costs = D(data["costs"])
        if data.get("quantity") is not None:
            lot, _ = lot_at(inst.lot_history, t.date)
            try:
                t.quantity = to_shares(int(data["quantity"]), data.get("unit", "acoes"), lot)
            except LedgerError as e:
                raise Invalid(str(e))
        lot, _ = lot_at(inst.lot_history, t.date)
        try:
            validate_market(t.quantity, lot, t.market)
        except LedgerError as e:
            raise Invalid(str(e))
        if D(t.price) <= 0 or D(t.costs) < 0:
            raise Invalid("preço deve ser positivo e custos não negativos")
        await s.flush()
        await _check_ledgers(s, owner, {t.instrument_id})
        _audit(s, owner, pid, "operacao", tid, "alterar", before, row_dict(t))
        return _trade_view(t, inst)


async def _delete_child(owner, pid, model, oid, entity, extra_check=None):
    async with session_factory()() as s, s.begin():
        await _get_portfolio(s, owner, pid)
        obj = (await s.execute(select(model).where(model.id == oid, model.portfolio_id == pid))).scalar_one_or_none()
        if not obj:
            raise NotFound("registro não encontrado")
        before = row_dict(obj)
        await s.delete(obj)
        await s.flush()
        if extra_check:
            await extra_check(s)
        _audit(s, owner, pid, entity, oid, "excluir", before=before)


async def delete_trade(owner: str, pid: int, tid: int):
    await _delete_child(owner, pid, EquityTransaction, tid, "operacao", lambda s: _check_ledgers(s, owner))


# ── eventos societários ──────────────────────────────────────────────────────

def _event_view(e: CorporateAction, ticker: str | None = None) -> dict:
    return {"id": e.id, "instrument_id": e.instrument_id, "ticker": ticker, "id_externo": e.external_id, "tipo": e.kind,
            "data": e.date.isoformat(), "novas": e.new_shares, "antigas": e.old_shares, "fonte": e.source,
            "situacao": e.status, "politica_fracoes": e.fraction_policy, "novo_lote": e.new_lot_size,
            "versao": e.version, "obs": e.notes}


async def add_event(owner: str, data: dict) -> dict:
    if data["kind"] not in ("desdobramento", "grupamento"):
        raise Invalid("tipo de evento não suportado no MVP")
    check_date(data["date"], "data efetiva", MAX_EVENT_AHEAD_DAYS)
    if int(data["new_shares"]) <= 0 or int(data["old_shares"]) <= 0:
        raise Invalid("fator inválido")
    if data["kind"] == "desdobramento" and int(data["new_shares"]) <= int(data["old_shares"]):
        raise Invalid("desdobramento precisa de mais ações novas do que antigas")
    if data["kind"] == "grupamento" and int(data["new_shares"]) >= int(data["old_shares"]):
        raise Invalid("grupamento precisa de menos ações novas do que antigas")
    async with session_factory()() as s, s.begin():
        inst = await ensure_instrument(s, owner, data["ticker"])
        ext = (data.get("external_id") or f"{data['kind']}-{data['date']}-{data['new_shares']}:{data['old_shares']}").strip()
        dup = (await s.execute(select(CorporateAction).where(CorporateAction.owner == owner,
                                                             CorporateAction.instrument_id == inst.id,
                                                             CorporateAction.external_id == ext))).scalar_one_or_none()
        if dup:
            raise Invalid("evento já registrado (mesmo identificador)")
        e = CorporateAction(owner=owner, instrument_id=inst.id, external_id=ext, kind=data["kind"], date=data["date"],
                            new_shares=int(data["new_shares"]), old_shares=int(data["old_shares"]),
                            source=data.get("source") or "informado pelo usuário",
                            status=data.get("status") or "a_confirmar", fraction_policy=data.get("fraction_policy"),
                            new_lot_size=data.get("new_lot_size"), notes=data.get("notes"))
        s.add(e)
        await s.flush()
        await _check_ledgers(s, owner, {inst.id})
        if e.new_lot_size and e.status == "confirmado":
            inst.lot_history = [*(inst.lot_history or []), {"since": e.date.isoformat(), "size": int(e.new_lot_size),
                                                              "source": f"evento {ext}"}]
        _audit(s, owner, None, "evento", e.id, "criar", after=row_dict(e))
        return _event_view(e, inst.ticker)


async def update_event(owner: str, eid: int, data: dict) -> dict:
    async with session_factory()() as s, s.begin():
        e = (await s.execute(select(CorporateAction).where(CorporateAction.id == eid, CorporateAction.owner == owner))).scalar_one_or_none()
        if not e:
            raise NotFound("evento não encontrado")
        check_date(data.get("date"), "data efetiva", MAX_EVENT_AHEAD_DAYS)
        before = row_dict(e)
        for k, col in (("date", "date"), ("status", "status"), ("source", "source"), ("fraction_policy", "fraction_policy"),
                       ("notes", "notes"), ("new_shares", "new_shares"), ("old_shares", "old_shares")):
            if data.get(k) is not None:
                setattr(e, col, data[k])
        e.version += 1
        await s.flush()
        await _check_ledgers(s, owner, {e.instrument_id})
        _audit(s, owner, None, "evento", eid, "alterar", before, row_dict(e))
        inst = await s.get(Instrument, e.instrument_id)
        return _event_view(e, inst.ticker if inst else None)


async def delete_event(owner: str, eid: int):
    async with session_factory()() as s, s.begin():
        e = (await s.execute(select(CorporateAction).where(CorporateAction.id == eid, CorporateAction.owner == owner))).scalar_one_or_none()
        if not e:
            raise NotFound("evento não encontrado")
        used = (await s.execute(select(FractionSettlementRow).where(FractionSettlementRow.corporate_action_id == eid))).first()
        if used:
            raise Invalid("há liquidação de fração ligada a este evento; apague-a antes")
        before = row_dict(e)
        await s.delete(e)
        await s.flush()
        await _check_ledgers(s, owner)
        _audit(s, owner, None, "evento", eid, "excluir", before=before)


async def list_events(owner: str) -> list[dict]:
    async with session_factory()() as s:
        insts = await _instruments(s, owner)
        evs = await _events(s, owner)
        return [_event_view(e, insts[iid].ticker if iid in insts else None)
                for iid, lst in evs.items() for e in sorted(lst, key=lambda x: x.date)]


async def add_settlement(owner: str, pid: int, data: dict) -> dict:
    check_date(data["date"], "data da liquidação")
    async with session_factory()() as s, s.begin():
        await _get_portfolio(s, owner, pid)
        e = (await s.execute(select(CorporateAction).where(CorporateAction.id == data["corporate_action_id"],
                                                           CorporateAction.owner == owner))).scalar_one_or_none()
        if not e:
            raise NotFound("evento não encontrado")
        if D(data["amount"]) < 0:
            raise Invalid("valor não pode ser negativo")
        r = FractionSettlementRow(portfolio_id=pid, corporate_action_id=e.id, date=data["date"], amount=D(data["amount"]),
                                  notes=data.get("notes"))
        s.add(r)
        await s.flush()
        await _check_ledgers(s, owner, {e.instrument_id})
        _audit(s, owner, pid, "liquidacao_fracao", r.id, "criar", after=row_dict(r))
        return row_dict(r)


async def delete_settlement(owner: str, pid: int, sid: int):
    await _delete_child(owner, pid, FractionSettlementRow, sid, "liquidacao_fracao")


# ── proventos e fluxos de caixa ──────────────────────────────────────────────

async def add_income(owner: str, pid: int, data: dict) -> dict:
    if data["kind"] not in ("dividendo", "jcp"):
        raise Invalid("tipo de provento deve ser dividendo ou jcp")
    if D(data["per_share"]) <= 0:
        raise Invalid("valor por ação deve ser positivo")
    if data["pay_date"] < data["record_date"]:
        raise Invalid("pagamento não pode ser antes da data-com")
    check_date(data["record_date"], "data-com")
    check_date(data["pay_date"], "pagamento")
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        if p.mode != "registro":
            raise Invalid("proventos só em carteira de registro")
        inst = await ensure_instrument(s, owner, data["ticker"])
        r = IncomeEvent(portfolio_id=pid, instrument_id=inst.id, kind=data["kind"], record_date=data["record_date"],
                        pay_date=data["pay_date"], per_share=D(data["per_share"]), eligible_qty=data.get("eligible_qty"),
                        net_amount=D(data["net_amount"]) if data.get("net_amount") is not None else None,
                        source=data.get("source") or "informado pelo usuário", notes=data.get("notes"))
        s.add(r)
        await s.flush()
        _audit(s, owner, pid, "provento", r.id, "criar", after=row_dict(r))
        return {**row_dict(r), "ticker": inst.ticker}


async def delete_income(owner: str, pid: int, iid: int):
    await _delete_child(owner, pid, IncomeEvent, iid, "provento")


async def add_cash_flow(owner: str, pid: int, data: dict) -> dict:
    if data["kind"] not in ("aporte", "retirada"):
        raise Invalid("tipo deve ser aporte ou retirada")
    check_date(data["date"], "data")
    if D(data["amount"]) <= 0:
        raise Invalid("valor deve ser positivo")
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        if p.mode != "registro":
            raise Invalid("aportes só em carteira de registro")
        r = CashFlow(portfolio_id=pid, date=data["date"], kind=data["kind"], amount=D(data["amount"]), notes=data.get("notes"))
        s.add(r)
        await s.flush()
        _audit(s, owner, pid, "fluxo", r.id, "criar", after=row_dict(r))
        return row_dict(r)


async def delete_cash_flow(owner: str, pid: int, fid: int):
    await _delete_child(owner, pid, CashFlow, fid, "fluxo")


# ── poupança ─────────────────────────────────────────────────────────────────

async def _poup_rates(s, start: date, end: date, fetch: bool = True) -> tuple[dict, dict]:
    if fetch:
        r = await md.bcb_series(s, "poupanca", start - timedelta(days=40), end)
    else:
        r = {"dados": {}, "fonte": None, "erro": None}
    return r["dados"], r


async def add_savings_account(owner: str, pid: int, data: dict) -> dict:
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        if p.mode != "registro":
            raise Invalid("poupança só em carteira de registro")
        a = SavingsAccount(portfolio_id=pid, label=data["label"].strip(), institution=data.get("institution"),
                           regime="atual", withdraw_policy=data.get("withdraw_policy") or "mais_recente")
        s.add(a)
        await s.flush()
        _audit(s, owner, pid, "poupanca", a.id, "criar", after=row_dict(a))
        return {**row_dict(a), "movimentos": []}


async def delete_savings_account(owner: str, pid: int, aid: int):
    async with session_factory()() as s, s.begin():
        await _get_portfolio(s, owner, pid)
        a = (await s.execute(select(SavingsAccount).where(SavingsAccount.id == aid, SavingsAccount.portfolio_id == pid)
                             .options(selectinload(SavingsAccount.movements)))).scalar_one_or_none()
        if not a:
            raise NotFound("poupança não encontrada")
        _audit(s, owner, pid, "poupanca", aid, "excluir", before=row_dict(a))
        for m in a.movements:
            await s.delete(m)
        await s.delete(a)


def _mov(m: SavingsMovement) -> dict:
    return {"date": m.date, "kind": m.kind, "amount": D(m.amount), "anniversary_day": m.anniversary_day}


async def add_savings_movement(owner: str, pid: int, aid: int, data: dict, fetch_rates: bool = True) -> dict:
    if data["kind"] not in ("aporte", "resgate"):
        raise Invalid("tipo deve ser aporte ou resgate")
    check_date(data["date"], "data")
    if D(data["amount"]) <= 0:
        raise Invalid("valor deve ser positivo")
    async with session_factory()() as s, s.begin():
        await _get_portfolio(s, owner, pid)
        a = (await s.execute(select(SavingsAccount).where(SavingsAccount.id == aid, SavingsAccount.portfolio_id == pid)
                             .options(selectinload(SavingsAccount.movements)))).scalar_one_or_none()
        if not a:
            raise NotFound("poupança não encontrada")
        m = SavingsMovement(account_id=aid, date=data["date"], kind=data["kind"], amount=D(data["amount"]),
                            anniversary_day=data.get("anniversary_day"))
        movs = [_mov(x) for x in a.movements] + [_mov(m)]
        first = min(x["date"] for x in movs)
        rates, _ = await _poup_rates(s, first, max(date.today(), data["date"]), fetch_rates)
        try:
            savings_balance(movs, rates, max(x["date"] for x in movs), a.withdraw_policy)
        except FixedIncomeError as e:
            raise Invalid(str(e))
        s.add(m)
        await s.flush()
        _audit(s, owner, pid, "poupanca_movimento", m.id, "criar", after=row_dict(m))
        return row_dict(m)


async def delete_savings_movement(owner: str, pid: int, aid: int, mid: int):
    async with session_factory()() as s, s.begin():
        await _get_portfolio(s, owner, pid)
        m = (await s.execute(select(SavingsMovement).join(SavingsAccount, SavingsAccount.id == SavingsMovement.account_id)
                             .where(SavingsMovement.id == mid, SavingsAccount.id == aid,
                                    SavingsAccount.portfolio_id == pid))).scalar_one_or_none()
        if not m:
            raise NotFound("movimento não encontrado")
        _audit(s, owner, pid, "poupanca_movimento", mid, "excluir", before=row_dict(m))
        await s.delete(m)


# ── CDB ──────────────────────────────────────────────────────────────────────

def _cdb_model(c: CdbApplication) -> Cdb:
    return Cdb(c.date, D(c.principal), c.rate_type, D(c.rate), c.maturity, c.day_count, c.grace_until, c.liquidity,
               [(r.date, D(r.amount)) for r in c.redemptions])


async def add_cdb(owner: str, pid: int, data: dict) -> dict:
    if data["rate_type"] not in ("pre", "pos_cdi"):
        raise Invalid("MVP aceita CDB prefixado ou pós-fixado em % do CDI")
    if D(data["principal"]) <= 0 or D(data["rate"]) <= 0:
        raise Invalid("principal e taxa devem ser positivos")
    if data["maturity"] <= data["date"]:
        raise Invalid("vencimento deve ser depois da aplicação")
    check_date(data["date"], "data da aplicação")
    check_date(data["maturity"], "vencimento", 366 * MAX_MATURITY_YEARS)
    if data.get("grace_until") and not (data["date"] <= data["grace_until"] <= data["maturity"]):
        raise Invalid("carência deve ficar entre a aplicação e o vencimento")
    if data.get("day_count", "du252") not in ("du252", "dc365", "dc360"):
        raise Invalid("base de dias inválida")
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        if p.mode != "registro":
            raise Invalid("CDB só em carteira de registro")
        c = CdbApplication(portfolio_id=pid, issuer=data["issuer"].strip(), label=data.get("label"), date=data["date"],
                           principal=D(data["principal"]), rate_type=data["rate_type"], rate=D(data["rate"]),
                           maturity=data["maturity"], grace_until=data.get("grace_until"),
                           liquidity=data.get("liquidity") or "vencimento", day_count=data.get("day_count") or "du252",
                           notes=data.get("notes"))
        s.add(c)
        await s.flush()
        _audit(s, owner, pid, "cdb", c.id, "criar", after=row_dict(c))
        return row_dict(c)


async def delete_cdb(owner: str, pid: int, cid: int):
    async with session_factory()() as s, s.begin():
        await _get_portfolio(s, owner, pid)
        c = (await s.execute(select(CdbApplication).where(CdbApplication.id == cid, CdbApplication.portfolio_id == pid)
                             .options(selectinload(CdbApplication.redemptions)))).scalar_one_or_none()
        if not c:
            raise NotFound("CDB não encontrado")
        _audit(s, owner, pid, "cdb", cid, "excluir", before=row_dict(c))
        for r in c.redemptions:
            await s.delete(r)
        await s.delete(c)


async def add_cdb_redemption(owner: str, pid: int, cid: int, data: dict) -> dict:
    async with session_factory()() as s, s.begin():
        await _get_portfolio(s, owner, pid)
        c = (await s.execute(select(CdbApplication).where(CdbApplication.id == cid, CdbApplication.portfolio_id == pid)
                             .options(selectinload(CdbApplication.redemptions)))).scalar_one_or_none()
        if not c:
            raise NotFound("CDB não encontrado")
        if D(data["amount"]) <= 0:
            raise Invalid("valor deve ser positivo")
        check_date(data["date"], "data do resgate")
        if data["date"] < c.date or data["date"] > c.maturity:
            raise Invalid("resgate fora do período da aplicação")
        model = _cdb_model(c)
        model.redemptions.append((data["date"], D(data["amount"])))
        cdi = {}
        if c.rate_type == "pos_cdi":
            cdi = (await md.bcb_series(s, "cdi", c.date, data["date"]))["dados"]
        try:
            cdb_value(model, data["date"], cdi)
        except FixedIncomeError as e:
            raise Invalid(str(e))
        r = CdbRedemption(cdb_id=cid, date=data["date"], amount=D(data["amount"]))
        s.add(r)
        await s.flush()
        _audit(s, owner, pid, "cdb_resgate", r.id, "criar", after=row_dict(r))
        return row_dict(r)


# ── carteira simulada (pesos) ────────────────────────────────────────────────

async def set_allocations(owner: str, pid: int, items: list[dict]) -> list[dict]:
    try:
        validate_weights([{"weight": D(i["weight"])} for i in items])
    except SimulationError as e:
        raise Invalid(str(e))
    for i in items:
        if i["kind"] not in ("acao", "cdb_pre", "cdb_pos", "poupanca", "caixa"):
            raise Invalid("tipo de ativo inválido para simulação")
        if i["kind"] == "acao" and not i.get("ticker"):
            raise Invalid("informe o ticker da ação")
        if i["kind"] in ("cdb_pre", "cdb_pos") and (i.get("rate") is None or D(i["rate"]) <= 0):
            raise Invalid("informe a taxa do CDB")
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        if p.mode != "simulada":
            raise Invalid("pesos só em carteira simulada")
        before = [row_dict(a) for a in p.allocations]
        for a in list(p.allocations):
            await s.delete(a)
        await s.flush()
        rows = []
        for i in items:
            a = PortfolioAllocation(portfolio_id=pid, kind=i["kind"], ticker=(i.get("ticker") or "").upper() or None,
                                    rate=D(i["rate"]) if i.get("rate") is not None else None, weight=D(i["weight"]))
            s.add(a)
            rows.append(a)
        await s.flush()
        _audit(s, owner, pid, "pesos", None, "alterar", {"itens": before}, {"itens": [row_dict(a) for a in rows]})
        p.updated_at = _now()
        return [row_dict(a) for a in rows]


# ── períodos ─────────────────────────────────────────────────────────────────

PERIODS = {"1M": 1, "3M": 3, "6M": 6, "1A": 12, "3A": 36, "5A": 60}


def _minus_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 - n, 12)
    y += d.year
    m += 1
    return date(y, m, min(d.day, _cal.monthrange(y, m)[1]))


def resolve_period(period: str, earliest: date, end: date, custom_start: date | None = None,
                   custom_end: date | None = None) -> tuple[date, date]:
    if period == "custom":
        if not custom_start:
            raise Invalid("informe a data inicial do período personalizado")
        a, b = custom_start, min(custom_end or end, end)
    elif period == "MAX":
        a, b = earliest, end
    elif period in PERIODS:
        a, b = max(earliest, _minus_months(end, PERIODS[period])), end
    else:
        raise Invalid("período inválido")
    if a >= b:
        raise Invalid("período sem dados suficientes")
    return a, b


# ── cálculo: livro, resumo e séries ──────────────────────────────────────────

async def _book(s, owner: str, p: Portfolio) -> tuple[Book, dict[int, Instrument]]:
    insts = await _instruments(s, owner)
    evs = await _events(s, owner)
    book = Book()
    for t in p.trades:
        book.trades.setdefault(t.instrument_id, []).append(_tr(t))
        book.instruments[t.instrument_id] = {"ticker": insts[t.instrument_id].ticker}
    for iid in list(book.trades):
        book.events[iid] = [_ev(e) for e in evs.get(iid, [])]
    ca = {e.id: e for lst in evs.values() for e in lst}
    for st in p.settlements:
        e = ca.get(st.corporate_action_id)
        if e:
            book.settlements.setdefault(e.instrument_id, []).append(
                FractionSettlement(f"{e.instrument_id}:{e.external_id}", st.date, D(st.amount)))
    book.incomes = [{"iid": i.instrument_id, "kind": i.kind, "record_date": i.record_date, "pay_date": i.pay_date,
                     "per_share": D(i.per_share), "eligible_qty": i.eligible_qty,
                     "net_amount": D(i.net_amount) if i.net_amount is not None else None} for i in p.incomes]
    book.cash_flows = [{"date": c.date, "kind": c.kind, "amount": D(c.amount)} for c in p.cash_flows]
    book.savings = [{"id": a.id, "label": a.label, "movements": [_mov(m) for m in a.movements]} for a in p.savings]
    book.cdbs = [CdbSpec(c.id, c.label or c.issuer, c.date, D(c.principal), c.rate_type, D(c.rate), c.maturity,
                         c.day_count, [(r.date, D(r.amount)) for r in c.redemptions]) for c in p.cdbs]
    return book, insts


def _first_date(p: Portfolio) -> date | None:
    ds = [t.date for t in p.trades] + [c.date for c in p.cash_flows] + [c.date for c in p.cdbs]
    ds += [m.date for a in p.savings for m in a.movements]
    if p.mode == "simulada":
        ds.append(p.start_date) if p.start_date else None
    first = min(ds) if ds else p.start_date
    return max(first, MIN_DATE) if first else None


async def _market(s, book: Book, start: date, end: date, need_cdi=True, need_poup=True):
    prices, sources, errors = {}, [], []
    for inst in book.instruments.values():
        r = await md.stock_series(s, inst["ticker"], start - timedelta(days=10), end)
        prices[inst["ticker"]] = r["px"]
        sources.append(r["fonte"])
        if r["erro"]:
            errors.append(f"{inst['ticker']}: {r['erro']}")
    cdi = poup = {}
    meta = {}
    if need_cdi:
        rc = await md.bcb_series(s, "cdi", start - timedelta(days=10), end)
        cdi = rc["dados"]
        meta["cdi"] = rc
        if rc["erro"]:
            errors.append(rc["erro"])
    if need_poup:
        rp = await md.bcb_series(s, "poupanca", start - timedelta(days=40), end)
        poup = rp["dados"]
        meta["poupanca"] = rp
        if rp["erro"]:
            errors.append(rp["erro"])
    return prices, cdi, poup, sorted(set(sources)), errors, meta


async def _registered_series(s, owner, p: Portfolio, end: date):
    book, insts = await _book(s, owner, p)
    first = _first_date(p)
    if first is None:
        return None
    prices, cdi, poup, sources, errors, meta = await _market(s, book, first, end, True, bool(book.savings))
    days = business_days(first, end)
    out = daily_values(book, prices, cdi, poup, days, as_of=end)
    return {"out": out, "book": book, "insts": insts, "prices": prices, "cdi": cdi, "poup": poup,
            "fontes": sources, "erros": errors, "meta": meta}


async def _simulated_series(s, owner, p: Portfolio, end: date, cdi=None, poup=None):
    if not p.allocations:
        return None
    start = max(p.start_date or (end - timedelta(days=365)), MIN_DATE)
    cfg = p.settings or {}
    capital = D(cfg.get("capital") or 10000)
    mode = cfg.get("modo_quantidade") or "inteiro"
    serie_kind = "tr" if cfg.get("serie") == "retorno_total" else "pxadj"
    days = business_days(start, end)
    series, weights, sources, errors = {}, [], [], []
    if cdi is None:
        rc = await md.bcb_series(s, "cdi", start - timedelta(days=10), end)
        cdi = rc["dados"]
        if rc["erro"]:
            errors.append(rc["erro"])
    for a in p.allocations:
        if a.kind == "acao":
            key = f"acao:{a.ticker}"
            r = await md.stock_series(s, a.ticker, start - timedelta(days=10), end)
            series[key] = r[serie_kind]
            sources.append(r["fonte"])
            if r["erro"]:
                errors.append(f"{a.ticker}: {r['erro']}")
            weights.append({"key": key, "kind": "acao", "weight": D(a.weight)})
        elif a.kind == "caixa":
            weights.append({"key": "caixa", "kind": "caixa", "weight": D(a.weight)})
        elif a.kind == "cdb_pos":
            key = f"cdb_pos:{a.rate}"
            series[key] = dict(cdi_index(sorted(cdi.items()), start, end, D(a.rate), ONE))
            # o índice vale também nos dias sem DI (fim de semana já fora do calendário)
            weights.append({"key": key, "kind": "renda_fixa", "weight": D(a.weight)})
        elif a.kind == "cdb_pre":
            key = f"cdb_pre:{a.rate}"
            from .fixed_income import prefixado
            series[key] = {d: prefixado(ONE, D(a.rate), start, d) for d in days}
            weights.append({"key": key, "kind": "renda_fixa", "weight": D(a.weight)})
        elif a.kind == "poupanca":
            if poup is None:
                rp = await md.bcb_series(s, "poupanca", start - timedelta(days=40), end)
                poup = rp["dados"]
                if rp["erro"]:
                    errors.append(rp["erro"])
            ref = poupanca_reference(poup, start, days, ONE)
            series["poupanca"] = {d: v for d, v in ref if v is not None}
            weights.append({"key": "poupanca", "kind": "renda_fixa", "weight": D(a.weight)})
    try:
        r = simulate(capital, weights, series, days, mode)
    except SimulationError as e:
        return {"erro": str(e)}
    return {"sim": r, "fontes": sorted(set(sources)), "erros": errors, "serie": serie_kind, "cdi": cdi}


def _ser(points):
    return [{"data": d.isoformat(), "valor": dec_str(v) if v is not None else None} for d, v in points]


async def portfolio_summary(owner: str, pid: int, as_of: date | None = None) -> dict:
    check_date(as_of, "data do resumo")
    end = as_of or date.today()
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        view = portfolio_view(p)
        if p.mode == "simulada":
            sim = await _simulated_series(s, owner, p, end)
            if not sim:
                return {**view, "estado": "configuracao_pendente", "mensagem": "Defina os pesos e a data inicial."}
            if "erro" in sim:
                return {**view, "estado": "erro", "mensagem": sim["erro"]}
            r = sim["sim"]
            vals = r["valores"]
            met = metric_summary(vals, rf_daily=sim["cdi"])
            return {**view, "estado": "ok", "simulacao": {
                "inicio": r["inicio"].isoformat(), "modo": r["modo"], "negociavel": r["negociavel"],
                "serie": sim["serie"], "quantidades": {k: dec_str(v) for k, v in r["quantidades"].items()},
                "caixa_residual": money(r["caixa_residual"]), "patrimonio": money(vals[-1][1]) if vals else None,
                "valores": _ser(vals)},
                "metricas": _metrics_json(met), "fontes": sim["fontes"], "avisos": sim["erros"],
                "pesos": [row_dict(a) for a in p.allocations]}

        reg = await _registered_series(s, owner, p, end)
        if not reg:
            return {**view, "estado": "vazia", "mensagem": "Registre operações, aportes, poupança ou CDB."}
        out, book, insts = reg["out"], reg["book"], reg["insts"]
        serie = out["serie"]
        last = serie[-1] if serie else None
        positions = []
        for iid, pos in out["posicoes"].items():
            inst = insts[iid]
            px_map = reg["prices"].get(inst.ticker, {})
            px_date = max((d for d in px_map if d <= end), default=None)
            px = px_map.get(px_date) if px_date else None
            lot, lot_src = lot_at(inst.lot_history, end)
            mv = pos.quantity * px if px is not None else None
            inc = ZERO
            for i in book.incomes:
                if i["iid"] != iid or i["pay_date"] > end:
                    continue
                if i["net_amount"] is not None:
                    inc += i["net_amount"]
                else:
                    q = i["eligible_qty"]
                    if q is None:
                        q = replay(book.trades[iid], book.events.get(iid, []), as_of=i["record_date"]).quantity
                    inc += D(i["per_share"]) * q
            positions.append({
                "instrument_id": iid, "ticker": inst.ticker, "nome": inst.name, "quantidade": pos.quantity,
                **decompose(pos.quantity, lot), "lote_origem": lot_src, "custo": money(pos.cost),
                "preco_medio": dec_str(pos.avg_price) if pos.avg_price is not None else None,
                "cotacao": dec_str(px) if px is not None else None,
                "cotacao_data": px_date.isoformat() if px_date else None,
                "valor_mercado": money(mv), "nao_realizado": money(mv - pos.cost) if mv is not None and pos.quantity else None,
                "realizado": money(pos.realized), "proventos": money(inc) if inc else "0.00",
                "fracoes_pendentes": [{"evento": f.event_id.split(":", 1)[1], "acoes": dec_str(f.shares),
                                       "custo": money(f.cost), "situacao": f.status} for f in pos.fractions],
                "eventos_aplicados": [x.split(":", 1)[1] for x in pos.applied_events],
                "eventos_ignorados": [{"id": x["id"].split(":", 1)[1], "motivo": x["motivo"]} for x in pos.skipped_events],
                "historico": [_json({k: v for k, v in st.items()}) for st in pos.steps],
            })
        # eventos conhecidos pelo provedor e não registrados (a conferir)
        for row in positions:
            sp = await md.stock_series(s, row["ticker"], _first_date(p), end)
            reg_dates = {e.date for e in book.events.get(row["instrument_id"], [])}
            row["eventos_provedor"] = [{"data": x["data"].isoformat(), "fator": dec_str(x["fator"])} for x in sp["splits"]
                                       if x["data"] >= _first_date(p) and x["data"] not in reg_dates]
            row["proventos_provedor"] = [{"data": x["data"].isoformat(), "valor_por_acao": dec_str(x["valor"])}
                                         for x in sp["dividendos"]][-12:]

        savings = []
        for a in p.savings:
            r = savings_balance([_mov(m) for m in a.movements], reg["poup"], end, a.withdraw_policy)
            savings.append({"id": a.id, "rotulo": a.label, "instituicao": a.institution, "regime": a.regime,
                            "politica_resgate": a.withdraw_policy,
                            "saldo": money(r["saldo"]), "rendimentos": money(r["rendimentos"]), "aportes": money(r["aportes"]),
                            "resgates": money(r["resgates"]),
                            "proximo_aniversario": r["proximo_aniversario"].isoformat() if r["proximo_aniversario"] else None,
                            "cobertura": r["cobertura"], "datas_base_sem_taxa": [x.isoformat() for x in r["datas_base_sem_taxa"]],
                            "movimentos": [{**row_dict(m)} for m in sorted(a.movements, key=lambda x: x.date)]})
        cdbs = []
        for c in p.cdbs:
            try:
                r = cdb_value(_cdb_model(c), end, reg["cdi"])
                cdbs.append({**row_dict(c), "saldo_bruto": money(r["saldo"]), "rendimento": money(r["rendimento"]),
                             "resgatado": money(r["resgatado"]), "situacao": r["status"], "cobertura": r["cobertura"],
                             "calculado_ate": r["ate"].isoformat() if r.get("ate") else None,
                             "resgates": [row_dict(x) for x in c.redemptions], "valor": "bruto (curva contratual)"})
            except FixedIncomeError as e:
                cdbs.append({**row_dict(c), "erro": str(e)})

        flows = {r["date"]: r["fluxo"] for r in serie}
        vals = [(r["date"], r["valor"]) for r in serie]
        met = metric_summary(vals, flows, rf_daily=reg["cdi"]) if vals else {}
        realized = sum((pos.realized for pos in out["posicoes"].values()), ZERO)
        unreal = sum((D(x["nao_realizado"]) for x in positions if x["nao_realizado"]), ZERO)
        trades = [_trade_view(t, insts.get(t.instrument_id)) for t in sorted(p.trades, key=lambda x: (x.date, x.id))]
        return {
            **view, "estado": "ok",
            "data": end.isoformat(),
            "patrimonio": money(last["valor"]) if last and last["valor"] is not None else None,
            "composicao": {k: money(last[k]) for k in ("acoes", "poupanca", "cdb", "caixa")} if last else {},
            "aportes": money(out["aportes"]), "aporte_automatico": money(out["aporte_automatico"]),
            "retiradas": money(out["retiradas"]), "proventos": money(out["proventos"]),
            "realizado": money(realized), "nao_realizado": money(unreal),
            "posicoes": positions, "poupancas": savings, "cdbs": cdbs, "operacoes": trades,
            "proventos_lista": [{**row_dict(i), "ticker": insts[i.instrument_id].ticker} for i in p.incomes],
            "fluxos": [row_dict(c) for c in sorted(p.cash_flows, key=lambda x: x.date)],
            "liquidacoes": [row_dict(x) for x in p.settlements],
            "metricas": _metrics_json(met),
            "avisos": out["avisos"] + reg["erros"],
            "fontes": reg["fontes"] + [m["fonte"] for m in reg["meta"].values()],
        }


def _metrics_json(m: dict) -> dict:
    return {k: (dec_str(v) if isinstance(v, Decimal) else v) for k, v in m.items()}


async def _series_for(s, owner, p: Portfolio, end: date):
    """(valores, fluxos, fontes, avisos) para comparação."""
    if p.mode == "simulada":
        sim = await _simulated_series(s, owner, p, end)
        if not sim or "erro" in sim:
            return None, {}, [], [sim["erro"] if sim else "carteira simulada sem pesos"]
        return sim["sim"]["valores"], {}, sim["fontes"], sim["erros"]
    reg = await _registered_series(s, owner, p, end)
    if not reg:
        return None, {}, [], ["carteira sem registros"]
    serie = reg["out"]["serie"]
    return [(r["date"], r["valor"]) for r in serie], {r["date"]: r["fluxo"] for r in serie}, reg["fontes"], reg["out"]["avisos"] + reg["erros"]


async def compare(owner: str, ids: list[int], period: str = "1A", benchmarks: list[str] | None = None,
                  cdi_sim: dict | None = None, custom_start: date | None = None, custom_end: date | None = None) -> dict:
    if not 1 <= len(ids) <= 5:
        raise Invalid("escolha de 1 a 5 carteiras")
    check_date(custom_start, "início do período")
    check_date(custom_end, "fim do período")
    benchmarks = benchmarks or ["cdi"]
    end = custom_end or date.today()
    async with session_factory()() as s, s.begin():
        raw = []
        for pid in ids:
            p = await _get_portfolio(s, owner, pid)
            vals, flows, fontes, avisos = await _series_for(s, owner, p, end)
            raw.append((p, vals, flows, fontes, avisos))
        firsts = [next((d for d, v in vals if v is not None and v > 0), None) for _, vals, *_ in raw if vals]
        if not firsts or any(f is None for f in firsts):
            earliest = None
        else:
            earliest = max(firsts)
        if earliest is None:
            return {"estado": "sem_dados", "mensagem": "Alguma carteira ainda não tem patrimônio para comparar.",
                    "carteiras": [{"id": p.id, "nome": p.name, "avisos": av} for p, _, _, _, av in raw]}
        a, b = resolve_period(period, earliest, end, custom_start, custom_end)

        rc = await md.bcb_series(s, "cdi", a - timedelta(days=10), b)
        cdi = rc["dados"]
        cdi_window = sorted((d, v) for d, v in cdi.items() if a <= d <= b)
        cdi_ret = None
        if cdi_window:
            idx = cdi_index(cdi_window, a, b, HUNDRED, ONE)
            # fator até b inclui o DI do último dia anterior a b
            f = ONE
            for d, r in cdi_window:
                if d < b:
                    f *= ONE + D(r) / HUNDRED
            cdi_ret = f - ONE

        def cut(vals):
            return [(d, v) for d, v in vals if a <= d <= b]

        cards, lines, rets_by = [], [], {}
        for p, vals, flows, fontes, avisos in raw:
            v = cut(vals)
            m = metric_summary(v, flows, rf_daily=cdi, bench_return=cdi_ret)
            rets = twr_returns(v, flows)
            idx = index_from_returns(rets)
            dd = drawdowns(idx)
            rets_by[p.id] = rets
            from .fixed_income import relative_to_cdi
            card = {"id": p.id, "nome": p.name, "modo": p.mode,
                    "patrimonio": money(v[-1][1]) if v and v[-1][1] is not None else None,
                    "aportes_periodo": money(sum((D(x) for d, x in flows.items() if a < d <= b and x > 0), ZERO)) if flows else None,
                    "resultado": money(v[-1][1] - v[0][1] - sum((D(x) for d, x in flows.items() if a < d <= b), ZERO))
                    if v and v[-1][1] is not None and v[0][1] is not None else None,
                    "metricas": _metrics_json(m),
                    "pct_cdi": dec_str(relative_to_cdi(m.get("retorno"), cdi_ret)) if m.get("retorno") is not None else None,
                    "fontes": fontes, "avisos": avisos,
                    "valorizacao": "mercado (ações) + curva (renda fixa), valores brutos"}
            cards.append(card)
            lines.append({"id": f"c{p.id}", "nome": p.name, "tipo": "carteira",
                          "base100": _ser(idx), "patrimonio": _ser(v), "drawdown": _ser(dd)})

        bench = []
        days = sorted({d for _, vals, *_ in raw for d, _v in cut(vals or [])})
        if "cdi" in benchmarks and cdi_window:
            idx = cdi_index(cdi_window, a, b, HUNDRED, HUNDRED)
            bench.append({"id": "cdi", "nome": "CDI (100%)", "tipo": "referencia", "base100": _ser(idx),
                          "drawdown": _ser(drawdowns(idx)), "fonte": rc["fonte"]})
        if cdi_sim and cdi_window:
            pct = D(cdi_sim.get("pct") or 100)
            cap = D(cdi_sim.get("capital") or 10000)
            idx = cdi_index(cdi_window, a, b, pct, HUNDRED)
            bench.append({"id": "cdi_sim", "nome": f"Simulação hipotética: {dec_str(pct)}% do CDI", "tipo": "hipotetica",
                          "base100": _ser(idx), "drawdown": _ser(drawdowns(idx)),
                          "patrimonio": _ser([(d, cap * v / HUNDRED) for d, v in idx]),
                          "aviso": "Série hipotética educacional; não é produto, contrato nem saldo real."})
        if "poupanca" in benchmarks:
            rp = await md.bcb_series(s, "poupanca", a - timedelta(days=40), b)
            ref = poupanca_reference(rp["dados"], a, days or business_days(a, b), HUNDRED)
            bench.append({"id": "poupanca", "nome": "Poupança (referência)", "tipo": "referencia", "base100": _ser(ref),
                          "fonte": rp["fonte"], "aviso": "Um depósito na data inicial; rende só nos aniversários."})
        if "ibovespa" in benchmarks:
            rb = await md.stock_series(s, "^BVSP", a - timedelta(days=10), b)
            px = sorted((d, v) for d, v in rb["px"].items() if a <= d <= b)
            if px:
                base = px[0][1]
                idx = [(d, v / base * HUNDRED) for d, v in px]
                bench.append({"id": "ibovespa", "nome": "Ibovespa", "tipo": "referencia", "base100": _ser(idx),
                              "drawdown": _ser(drawdowns(idx)), "fonte": rb["fonte"],
                              "aviso": "Índice de preço (sem proventos)."})

        corr = []
        ids_ = list(rets_by)
        for i in range(len(ids_)):
            for j in range(i + 1, len(ids_)):
                c = correlation(rets_by[ids_[i]], rets_by[ids_[j]])
                corr.append({"a": ids_[i], "b": ids_[j], "valor": round(c, 4) if c is not None else None})

        return {
            "estado": "ok", "periodo": {"chave": period, "inicio": a.isoformat(), "fim": b.isoformat(),
                                        "frequencia": "diária (dias úteis)"},
            "cdi_periodo": dec_str(cdi_ret) if cdi_ret is not None else None,
            "carteiras": cards, "linhas": lines, "referencias": bench, "correlacoes": corr,
            "fonte_cdi": rc["fonte"], "cdi_atualizado_ate": rc["ultima_data"].isoformat() if rc["ultima_data"] else None,
            "metodologia": {
                "retorno": "TWR diário: (V_t − fluxo_t) / V_{t−1} − 1, fluxo no fim do dia",
                "anualizado": "(1 + r)^(252/n) − 1, só com 1 ano ou mais de dados",
                "volatilidade": "desvio padrão amostral dos retornos diários × √252",
                "sharpe": "excesso diário sobre o CDI do dia, média/desvio × √252",
                "drawdown": "índice / máximo anterior − 1",
                "pct_cdi": "retorno da carteira / retorno do CDI × 100 (N/D se o CDI não for positivo)",
                "valores": "brutos; renda fixa pela curva contratual, ações pelo fechamento do provedor",
            },
        }


async def monte_carlo(
    owner: str, pid: int, *, modo: str = "padrao", anos: int = 5,
    capital: Decimal | None = None, aporte_mensal: Decimal = ZERO,
    simulacoes: int = 1000, semente: int = 20261130,
    retorno_anual_pct: Decimal | None = None, volatilidade_anual_pct: Decimal | None = None,
    meta: Decimal | None = None, data_base: date | None = None,
) -> dict:
    """Projeção educacional a partir dos retornos TWR da carteira do dono.

    No modo `padrao`, usa o histórico real; no `personalizado`, as premissas
    informadas substituem o histórico. `data_base` permite fixar a data inicial
    da projeção (padrão: hoje) sem expor dados de outro usuário.
    """
    check_date(data_base, "data base da simulação")
    end = data_base or date.today()
    async with session_factory()() as s, s.begin():
        p = await _get_portfolio(s, owner, pid)
        vals, flows, fontes, avisos = await _series_for(s, owner, p, end)
        usable = [(d, v) for d, v in (vals or []) if v is not None]
        cap = D(capital) if capital is not None else (usable[-1][1] if usable else None)
        if cap is None or cap <= ZERO:
            return {"estado": "sem_dados",
                    "mensagem": "A carteira ainda não tem patrimônio; informe um capital inicial.",
                    "carteira": {"id": p.id, "nome": p.name, "modo": p.mode}}
        rets = [(d, r) for d, r in twr_returns(usable, flows) if r is not None]
        try:
            result = simulate_monte_carlo(
                rets, capital=cap, aporte_mensal=aporte_mensal, anos=anos,
                simulacoes=simulacoes, semente=semente, modo=modo,
                retorno_anual_pct=retorno_anual_pct, volatilidade_anual_pct=volatilidade_anual_pct,
                meta=meta, hoje=end,
            )
        except SimulationError as e:
            if "histórico insuficiente" in str(e):
                return {"estado": "sem_historico", "mensagem": str(e),
                        "sugestao": "Escolha o modo personalizado para informar retorno e volatilidade.",
                        "carteira": {"id": p.id, "nome": p.name, "modo": p.mode}}
            raise Invalid(str(e)) from e
        result["carteira"] = {"id": p.id, "nome": p.name, "modo": p.mode}
        result["fontes"] = fontes
        result["avisos"] = list(result.get("avisos") or []) + list(avisos or [])
        return result


async def audit_log(owner: str, pid: int, limit: int = 100) -> list[dict]:
    async with session_factory()() as s:
        await _get_portfolio(s, owner, pid)
        rows = (await s.execute(select(PortfolioAudit).where(PortfolioAudit.owner == owner, PortfolioAudit.portfolio_id == pid)
                                .order_by(PortfolioAudit.id.desc()).limit(limit))).scalars().all()
        return [row_dict(r) for r in rows]


async def series_view(name: str, start: date, end: date, pct=None, capital=None) -> dict:
    async with session_factory()() as s, s.begin():
        if name in md.SGS:
            r = await md.bcb_series(s, name, start, end)
            pts = sorted(r["dados"].items())
            out = {"serie": _ser(pts), "fonte": r["fonte"], "unidade": r["unidade"], "erro": r["erro"],
                   "ultima_data": r["ultima_data"].isoformat() if r["ultima_data"] else None}
            if name == "cdi" and pts:
                idx = cdi_index(pts, start, end, HUNDRED, HUNDRED)
                out["indice"] = _ser(idx)
                f = ONE
                for d, r in pts:
                    if d < end:
                        f *= ONE + D(r) / HUNDRED
                out["acumulado"] = dec_str(f - ONE)
                if pct is not None:
                    sim = cdi_index(pts, start, end, D(pct), D(capital or 10000))
                    out["simulacao"] = {"pct": dec_str(D(pct)), "capital": money(D(capital or 10000)),
                                        "valores": _ser(sim), "final": money(sim[-1][1]) if sim else None,
                                        "aviso": "Simulação hipotética educacional: não é produto, contrato nem saldo real."}
            return out
        raise Invalid("série desconhecida")
