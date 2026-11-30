"""API das carteiras comparativas (/api/v1/carteiras). Exige login; o dono é o usuário do token."""
from __future__ import annotations

from datetime import date as Date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from backend.api.auth import get_current_user
from backend.portfolio import service as svc
from backend.portfolio.equity import (
    LedgerError, Trade, decompose, lot_value, market_snapshot, replay, split_preview, to_shares, validate_market,
)
from backend.portfolio.num import money, s as dec_str

router = APIRouter(prefix="/api/v1/carteiras", tags=["carteiras"])

Money = Decimal


def _err(e: Exception):
    if isinstance(e, svc.NotFound):
        raise HTTPException(404, str(e))
    if isinstance(e, (svc.Invalid, LedgerError, ValueError)):
        raise HTTPException(422, str(e))
    raise e


async def call(coro):
    try:
        return await coro
    except (svc.NotFound, svc.Invalid, LedgerError, ValueError) as e:
        _err(e)


# ── modelos de entrada ───────────────────────────────────────────────────────

class NewPortfolio(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    mode: Literal["registro", "simulada"]
    start_date: Date | None = None
    settings: dict | None = None


class EditPortfolio(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    start_date: Date | None = None
    settings: dict | None = None


class Duplicate(BaseModel):
    name: str | None = Field(default=None, max_length=80)


class NewTrade(BaseModel):
    ticker: str = Field(min_length=3, max_length=16)
    date: Date
    side: Literal["compra", "venda"]
    quantity: int = Field(gt=0)
    unit: Literal["acoes", "lotes"] = "acoes"
    price: Money = Field(gt=0, max_digits=20, decimal_places=8)
    costs: Money = Field(default=Decimal(0), ge=0, max_digits=20, decimal_places=8)
    market: Literal["padrao", "fracionario"] = "padrao"
    notes: str | None = Field(default=None, max_length=500)


class EditTrade(BaseModel):
    date: Date | None = None
    side: Literal["compra", "venda"] | None = None
    quantity: int | None = Field(default=None, gt=0)
    unit: Literal["acoes", "lotes"] = "acoes"
    price: Money | None = Field(default=None, gt=0, max_digits=20, decimal_places=8)
    costs: Money | None = Field(default=None, ge=0, max_digits=20, decimal_places=8)
    market: Literal["padrao", "fracionario"] | None = None
    notes: str | None = Field(default=None, max_length=500)


class NewEvent(BaseModel):
    ticker: str = Field(min_length=3, max_length=16)
    kind: Literal["desdobramento", "grupamento"]
    date: Date
    new_shares: int = Field(gt=0)
    old_shares: int = Field(gt=0)
    external_id: str | None = Field(default=None, max_length=80)
    source: str = Field(min_length=3, max_length=200)
    status: Literal["confirmado", "a_confirmar"] = "a_confirmar"
    fraction_policy: str | None = Field(default=None, max_length=200)
    new_lot_size: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=500)


class EditEvent(BaseModel):
    date: Date | None = None
    status: Literal["confirmado", "a_confirmar"] | None = None
    source: str | None = Field(default=None, max_length=200)
    fraction_policy: str | None = Field(default=None, max_length=200)
    new_shares: int | None = Field(default=None, gt=0)
    old_shares: int | None = Field(default=None, gt=0)
    notes: str | None = Field(default=None, max_length=500)


class NewSettlement(BaseModel):
    corporate_action_id: int
    date: Date
    amount: Money = Field(ge=0, max_digits=20, decimal_places=8)
    notes: str | None = None


class NewIncome(BaseModel):
    ticker: str = Field(min_length=3, max_length=16)
    kind: Literal["dividendo", "jcp"]
    record_date: Date
    pay_date: Date
    per_share: Money = Field(gt=0, max_digits=20, decimal_places=10)
    eligible_qty: int | None = Field(default=None, gt=0)
    net_amount: Money | None = Field(default=None, ge=0, max_digits=20, decimal_places=8)
    source: str | None = Field(default=None, max_length=200)
    notes: str | None = None


class NewCashFlow(BaseModel):
    date: Date
    kind: Literal["aporte", "retirada"]
    amount: Money = Field(gt=0, max_digits=20, decimal_places=8)
    notes: str | None = None


class NewSavings(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    institution: str | None = Field(default=None, max_length=80)
    withdraw_policy: Literal["mais_recente", "mais_antigo"] = "mais_recente"


class NewSavingsMovement(BaseModel):
    date: Date
    kind: Literal["aporte", "resgate"]
    amount: Money = Field(gt=0, max_digits=20, decimal_places=8)
    anniversary_day: int | None = Field(default=None, ge=1, le=28)


class NewCdb(BaseModel):
    issuer: str = Field(min_length=1, max_length=80)
    label: str | None = Field(default=None, max_length=80)
    date: Date
    principal: Money = Field(gt=0, max_digits=20, decimal_places=8)
    rate_type: Literal["pre", "pos_cdi"]
    rate: Money = Field(gt=0, max_digits=14, decimal_places=8)
    maturity: Date
    grace_until: Date | None = None
    liquidity: Literal["diaria", "vencimento"] = "vencimento"
    day_count: Literal["du252", "dc365", "dc360"] = "du252"
    notes: str | None = None


class NewRedemption(BaseModel):
    date: Date
    amount: Money = Field(gt=0, max_digits=20, decimal_places=8)


class Allocation(BaseModel):
    kind: Literal["acao", "cdb_pre", "cdb_pos", "poupanca", "caixa"]
    ticker: str | None = Field(default=None, max_length=16)
    rate: Money | None = Field(default=None, gt=0)
    weight: Money = Field(ge=0, le=100)


class Allocations(BaseModel):
    items: list[Allocation] = Field(min_length=1, max_length=30)


class CompareReq(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=5)
    period: Literal["1M", "3M", "6M", "1A", "3A", "5A", "MAX", "custom"] = "1A"
    start: Date | None = None
    end: Date | None = None
    benchmarks: list[Literal["cdi", "poupanca", "ibovespa"]] = ["cdi"]
    cdi_sim: dict | None = None


class MonteCarloReq(BaseModel):
    modo: Literal["padrao", "personalizado"] = "padrao"
    anos: int = Field(default=5, ge=1, le=20)
    capital: Money | None = Field(default=None, gt=0, max_digits=20, decimal_places=8)
    aporte_mensal: Money = Field(default=Decimal(0), ge=0, max_digits=20, decimal_places=8)
    simulacoes: int = Field(default=1000, ge=100, le=2000)
    semente: int = Field(default=20261130, ge=0, le=2 ** 31 - 1)
    retorno_anual_pct: Money | None = Field(default=None, ge=-50, le=100, max_digits=8, decimal_places=4)
    volatilidade_anual_pct: Money | None = Field(default=None, ge=0, le=100, max_digits=8, decimal_places=4)
    meta: Money | None = Field(default=None, gt=0, max_digits=20, decimal_places=8)
    data_base: Date | None = None


class InstrumentEdit(BaseModel):
    lot_history: list[dict] | None = None
    name: str | None = None
    sector: str | None = None
    status: Literal["ativo", "inativo"] | None = None


class CalcOp(BaseModel):
    date: Date
    side: Literal["compra", "venda"]
    quantity: int = Field(gt=0)
    price: Money = Field(gt=0)
    costs: Money = Field(default=Decimal(0), ge=0)


class CalcAvg(BaseModel):
    operations: list[CalcOp] = Field(min_length=1, max_length=200)
    quote: Money | None = Field(default=None, gt=0)


class CalcLot(BaseModel):
    quantity: int = Field(gt=0)
    unit: Literal["acoes", "lotes"] = "acoes"
    lot: int = Field(default=100, gt=0)
    price: Money = Field(gt=0)
    costs: Money = Field(default=Decimal(0), ge=0)
    market: Literal["padrao", "fracionario"] = "padrao"


class CalcEvent(BaseModel):
    quantity: int = Field(gt=0)
    avg_price: Money = Field(gt=0)
    new_shares: int = Field(gt=0)
    old_shares: int = Field(gt=0)
    lot: int = Field(default=100, gt=0)


# ── rotas fixas (antes de /{pid}) ────────────────────────────────────────────

@router.get("")
async def list_(user: str = Depends(get_current_user)):
    return await svc.list_portfolios(user)


@router.post("", status_code=201)
async def create(body: NewPortfolio, user: str = Depends(get_current_user)):
    return await call(svc.create_portfolio(user, body.model_dump()))


@router.post("/comparar")
async def compare(body: CompareReq, user: str = Depends(get_current_user)):
    return await call(svc.compare(user, body.ids, body.period, body.benchmarks, body.cdi_sim, body.start, body.end))


@router.post("/{pid}/montecarlo")
async def monte_carlo(pid: int, body: MonteCarloReq, user: str = Depends(get_current_user)):
    """Faixas de projeção educacional da carteira do usuário do token."""
    return await call(svc.monte_carlo(user, pid, **body.model_dump()))


@router.get("/ativos")
async def instruments(user: str = Depends(get_current_user)):
    return await svc.list_instruments(user)


@router.patch("/ativos/{iid}")
async def edit_instrument(iid: int, body: InstrumentEdit, user: str = Depends(get_current_user)):
    return await call(svc.update_instrument(user, iid, body.model_dump()))


@router.get("/eventos")
async def events(user: str = Depends(get_current_user)):
    return await svc.list_events(user)


@router.post("/eventos", status_code=201)
async def add_event(body: NewEvent, user: str = Depends(get_current_user)):
    return await call(svc.add_event(user, body.model_dump()))


@router.patch("/eventos/{eid}")
async def edit_event(eid: int, body: EditEvent, user: str = Depends(get_current_user)):
    return await call(svc.update_event(user, eid, body.model_dump()))


@router.delete("/eventos/{eid}", status_code=204)
async def del_event(eid: int, user: str = Depends(get_current_user)):
    await call(svc.delete_event(user, eid))


@router.get("/series/{name}")
async def series(name: Literal["cdi", "selic_meta", "poupanca"], inicio: Date = Query(...), fim: Date = Query(...),
                 pct: Decimal | None = Query(None, gt=0, le=1000), capital: Decimal | None = Query(None, gt=0),
                 user: str = Depends(get_current_user)):
    if (fim - inicio).days > 366 * 20 or fim < inicio:
        raise HTTPException(422, "intervalo inválido")
    try:
        svc.check_date(inicio, "início")
        svc.check_date(fim, "fim")
    except svc.Invalid as e:
        raise HTTPException(422, str(e))
    return await call(svc.series_view(name, inicio, fim, pct, capital))


@router.post("/ferramentas/preco-medio")
async def calc_avg(body: CalcAvg, user: str = Depends(get_current_user)):
    try:
        trades = [Trade(o.date, o.side, o.quantity, o.price, o.costs, seq=i) for i, o in enumerate(body.operations)]
        pos = replay(trades)
    except LedgerError as e:
        raise HTTPException(422, str(e))
    snap = market_snapshot(pos, body.quote)
    return {"quantidade": pos.quantity, "custo": money(pos.cost),
            "preco_medio": dec_str(pos.avg_price) if pos.avg_price is not None else None,
            "realizado": money(pos.realized), "valor_mercado": money(snap["valor_mercado"]),
            "nao_realizado": money(snap["nao_realizado"]),
            "passos": [svc._json(st) for st in pos.steps]}


@router.post("/ferramentas/lote")
async def calc_lot(body: CalcLot, user: str = Depends(get_current_user)):
    try:
        shares = to_shares(body.quantity, body.unit, body.lot)
        valid, msg = True, None
        try:
            validate_market(shares, body.lot, body.market)
        except LedgerError as e:
            valid, msg = False, str(e)
    except LedgerError as e:
        raise HTTPException(422, str(e))
    gross = shares * body.price
    return {"acoes": shares, **decompose(shares, body.lot), "valor_lote": money(lot_value(body.price, body.lot)),
            "valor_bruto": money(gross), "desembolso_compra": money(gross + body.costs),
            "valido_no_mercado": valid, "mensagem": msg}


@router.post("/ferramentas/evento")
async def calc_event(body: CalcEvent, user: str = Depends(get_current_user)):
    r = split_preview(body.quantity, body.avg_price, body.new_shares, body.old_shares, body.lot)
    return svc._json(r)


# ── carteira ─────────────────────────────────────────────────────────────────

@router.get("/{pid}")
async def get_(pid: int, user: str = Depends(get_current_user)):
    return await call(svc.get_portfolio(user, pid))


@router.patch("/{pid}")
async def edit(pid: int, body: EditPortfolio, user: str = Depends(get_current_user)):
    return await call(svc.update_portfolio(user, pid, body.model_dump(exclude_unset=True)))


@router.delete("/{pid}", status_code=204)
async def delete(pid: int, user: str = Depends(get_current_user)):
    await call(svc.delete_portfolio(user, pid))


@router.post("/{pid}/duplicar", status_code=201)
async def duplicate(pid: int, body: Duplicate, user: str = Depends(get_current_user)):
    return await call(svc.duplicate_portfolio(user, pid, body.name))


@router.get("/{pid}/resumo")
async def summary(pid: int, data: Date | None = None, user: str = Depends(get_current_user)):
    return await call(svc.portfolio_summary(user, pid, data))


@router.get("/{pid}/auditoria")
async def audit(pid: int, user: str = Depends(get_current_user)):
    return await call(svc.audit_log(user, pid))


@router.post("/{pid}/operacoes", status_code=201)
async def add_trade(pid: int, body: NewTrade, user: str = Depends(get_current_user)):
    info = await call(svc.validate_ticker(user, body.ticker, body.date))
    return await call(svc.add_trade(user, pid, body.model_dump(), info))


@router.patch("/{pid}/operacoes/{tid}")
async def edit_trade(pid: int, tid: int, body: EditTrade, user: str = Depends(get_current_user)):
    return await call(svc.update_trade(user, pid, tid, body.model_dump(exclude_unset=True)))


@router.delete("/{pid}/operacoes/{tid}", status_code=204)
async def del_trade(pid: int, tid: int, user: str = Depends(get_current_user)):
    await call(svc.delete_trade(user, pid, tid))


@router.post("/{pid}/proventos", status_code=201)
async def add_income(pid: int, body: NewIncome, user: str = Depends(get_current_user)):
    return await call(svc.add_income(user, pid, body.model_dump()))


@router.delete("/{pid}/proventos/{iid}", status_code=204)
async def del_income(pid: int, iid: int, user: str = Depends(get_current_user)):
    await call(svc.delete_income(user, pid, iid))


@router.post("/{pid}/fluxos", status_code=201)
async def add_flow(pid: int, body: NewCashFlow, user: str = Depends(get_current_user)):
    return await call(svc.add_cash_flow(user, pid, body.model_dump()))


@router.delete("/{pid}/fluxos/{fid}", status_code=204)
async def del_flow(pid: int, fid: int, user: str = Depends(get_current_user)):
    await call(svc.delete_cash_flow(user, pid, fid))


@router.post("/{pid}/liquidacoes", status_code=201)
async def add_settlement(pid: int, body: NewSettlement, user: str = Depends(get_current_user)):
    return await call(svc.add_settlement(user, pid, body.model_dump()))


@router.delete("/{pid}/liquidacoes/{sid}", status_code=204)
async def del_settlement(pid: int, sid: int, user: str = Depends(get_current_user)):
    await call(svc.delete_settlement(user, pid, sid))


@router.post("/{pid}/poupancas", status_code=201)
async def add_savings(pid: int, body: NewSavings, user: str = Depends(get_current_user)):
    return await call(svc.add_savings_account(user, pid, body.model_dump()))


@router.delete("/{pid}/poupancas/{aid}", status_code=204)
async def del_savings(pid: int, aid: int, user: str = Depends(get_current_user)):
    await call(svc.delete_savings_account(user, pid, aid))


@router.post("/{pid}/poupancas/{aid}/movimentos", status_code=201)
async def add_savings_mov(pid: int, aid: int, body: NewSavingsMovement, user: str = Depends(get_current_user)):
    return await call(svc.add_savings_movement(user, pid, aid, body.model_dump()))


@router.delete("/{pid}/poupancas/{aid}/movimentos/{mid}", status_code=204)
async def del_savings_mov(pid: int, aid: int, mid: int, user: str = Depends(get_current_user)):
    await call(svc.delete_savings_movement(user, pid, aid, mid))


@router.post("/{pid}/cdbs", status_code=201)
async def add_cdb(pid: int, body: NewCdb, user: str = Depends(get_current_user)):
    return await call(svc.add_cdb(user, pid, body.model_dump()))


@router.delete("/{pid}/cdbs/{cid}", status_code=204)
async def del_cdb(pid: int, cid: int, user: str = Depends(get_current_user)):
    await call(svc.delete_cdb(user, pid, cid))


@router.post("/{pid}/cdbs/{cid}/resgates", status_code=201)
async def add_redemption(pid: int, cid: int, body: NewRedemption, user: str = Depends(get_current_user)):
    return await call(svc.add_cdb_redemption(user, pid, cid, body.model_dump()))


@router.put("/{pid}/pesos")
async def set_weights(pid: int, body: Allocations, user: str = Depends(get_current_user)):
    return await call(svc.set_allocations(user, pid, [i.model_dump() for i in body.items]))
