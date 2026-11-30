"""Casos obrigatórios do módulo de carteiras (fixtures sintéticas, valores fictícios)."""
from datetime import date, timedelta
from decimal import Decimal as Dec

import pytest

from backend.portfolio.equity import (
    CorporateEvent, FractionSettlement, LedgerError, Trade, base_ticker, decompose, lot_at,
    market_snapshot, replay, split_preview, to_shares, validate_market,
)
from backend.portfolio.fixed_income import (
    Cdb, FixedIncomeError, cdb_value, cdi_factor, cdi_index, poupanca_rate_rule, prefixado,
    relative_to_cdi, savings_balance,
)
from backend.portfolio.metrics import correlation, drawdowns, index_from_returns, summary, twr_returns
from backend.portfolio.simulation import SimulationError, simulate, validate_weights
from backend.portfolio.valuation import Book, CdbSpec, daily_values
from backend.portfolio.calendar_br import business_days, business_days_between

d = date

# Datas do teste: deslocamentos (em dias) a partir de uma data de referência.
REF = date(2026, 11, 5)


def dia(n):
    return REF + timedelta(days=n)


def buy(dt, q, p, c=0, **kw):
    return Trade(dt, "compra", q, Dec(str(p)), Dec(str(c)), **kw)


def sell(dt, q, p, c=0, **kw):
    return Trade(dt, "venda", q, Dec(str(p)), Dec(str(c)), **kw)


# 1 ─ preço médio
def test_1_average_price():
    pos = replay([buy(dia(-304), 100, 20), buy(dia(-303), 50, 26)])
    assert pos.quantity == 150
    assert pos.cost == Dec("3300")
    assert pos.avg_price == Dec("22")


# 2 ─ venda parcial
def test_2_partial_sale_keeps_average():
    pos = replay([buy(dia(-304), 100, 20), buy(dia(-303), 50, 26), sell(dia(-302), 30, 25)])
    assert pos.quantity == 120
    assert pos.cost == Dec("2640")
    assert pos.avg_price == Dec("22")
    assert pos.realized == Dec("90")
    snap = market_snapshot(pos, Dec("25"))
    assert snap["valor_mercado"] == Dec("3000")
    assert snap["nao_realizado"] == Dec("360")


# 3 ─ custos e reabertura
def test_3_costs_zero_and_reopen():
    pos = replay([buy(dia(-304), 10, 10, 2)])
    assert pos.cost == Dec("102")
    assert pos.avg_price == Dec("10.2")
    pos = replay([buy(dia(-304), 10, 10, 2), sell(dia(-303), 10, 11)])
    assert pos.quantity == 0 and pos.cost == 0 and pos.avg_price is None
    assert pos.realized == Dec("8")
    pos = replay([buy(dia(-304), 10, 10, 2), sell(dia(-303), 10, 11), buy(dia(-302), 5, 30)])
    assert pos.avg_price == Dec("30")


# 4 ─ lotes e fracionário
def test_4_lots_and_fractional():
    assert to_shares(2, "lotes", 100) == 200
    assert decompose(135, 100) == {"lotes": 1, "restante": 35, "lote": 100}
    validate_market(200, 100, "padrao")
    validate_market(99, 100, "fracionario")
    validate_market(1, 100, "fracionario")
    for bad, mk in ((135, "padrao"), (100, "fracionario"), (0, "fracionario")):
        with pytest.raises(LedgerError):
            validate_market(bad, 100, mk)
    # catálogo com lote 10
    assert decompose(135, 10) == {"lotes": 13, "restante": 5, "lote": 10}
    validate_market(9, 10, "fracionario")
    with pytest.raises(LedgerError):
        validate_market(15, 10, "padrao")
    # lote vem do histórico; sem histórico é premissa 100
    assert lot_at(None) == (100, "premissa")
    assert lot_at([{"since": "2026-11-05", "size": 10, "source": "catálogo"}], d(2026, 11, 20)) == (10, "catálogo")
    # ticker fracionário consolida no mesmo instrumento
    assert base_ticker("ABCD3F", {"ABCD3"}) == "ABCD3"
    assert base_ticker("ABCD3F", set()) == "ABCD3F"          # não remove sufixo sem catálogo
    pos = replay([buy(dia(-304), 100, 10, ticker="ABCD3"), buy(dia(-303), 35, 10, market="fracionario", ticker="ABCD3F")])
    assert pos.quantity == 135
    assert decompose(pos.quantity, 100) == {"lotes": 1, "restante": 35, "lote": 100}


# 5 ─ desdobramento e grupamento, idempotência
def test_5_split_and_reverse_split():
    trades = [buy(dia(-304), 100, 20)]
    split = CorporateEvent("EV-1", dia(-277), "desdobramento", 2, 1)
    pos = replay(trades, [split])
    assert (pos.quantity, pos.avg_price, pos.cost) == (200, Dec(10), Dec(2000))
    rev = CorporateEvent("EV-2", dia(-249), "grupamento", 1, 10)
    pos = replay(trades, [split, rev])
    assert (pos.quantity, pos.avg_price, pos.cost) == (20, Dec(100), Dec(2000))
    # aplicar duas vezes o mesmo evento não muda nada
    pos2 = replay(trades, [split, split, rev, rev])
    assert (pos2.quantity, pos2.cost) == (20, Dec(2000))
    assert [s["motivo"] for s in pos2.skipped_events] == ["duplicado", "duplicado"]
    # lote não muda com o evento
    prev = split_preview(100, 20, 2, 1, 100)
    assert prev["lote"] == 100 and prev["depois"]["valor_lote"] == Dec(1000)
    prev = split_preview(200, 10, 1, 10, 100)
    assert prev["depois"]["valor_lote"] == Dec(10000)


# 6 ─ fração pendente e eventos fora da data
def test_6_fraction_right_pending():
    trades = [buy(dia(-304), 105, 20)]
    rev = CorporateEvent("EV-3", dia(-277), "grupamento", 1, 10)
    pos = replay(trades, [rev])
    assert pos.quantity == 10
    assert pos.cost == Dec(2000)
    assert len(pos.fractions) == 1
    f = pos.fractions[0]
    assert f.shares == Dec("0.5") and f.cost == Dec(100) and f.status == "pendente"
    # sem liquidação inventada; ao liquidar, baixa e resultado
    pos = replay(trades, [rev], [FractionSettlement("EV-3", dia(-249), Dec("110"))])
    assert pos.fractions[0].status == "liquidado" and pos.realized == Dec(10)
    # evento antes da posição ou depois da data de corte não altera
    early = CorporateEvent("EV-0", dia(-339), "desdobramento", 2, 1)
    assert replay(trades, [early]).quantity == 105
    assert replay(trades, [rev], as_of=dia(-278)).quantity == 105
    # não confirmado não entra
    assert replay(trades, [CorporateEvent("EV-9", dia(-277), "grupamento", 1, 10, status="a_confirmar")]).quantity == 105


# 7 ─ sem dupla contagem de eventos e proventos
def test_7_no_double_counting():
    days = business_days(dia(-304), dia(-300))
    book = Book(
        instruments={1: {"ticker": "ABCD3"}},
        trades={1: [buy(dia(-304), 100, 20)]},
        events={1: [CorporateEvent("EV-1", dia(-302), "desdobramento", 2, 1)]},
        incomes=[{"iid": 1, "kind": "dividendo", "record_date": dia(-303), "pay_date": dia(-301),
                  "per_share": Dec("0.5"), "eligible_qty": None, "net_amount": None}],
        cash_flows=[{"date": dia(-304), "kind": "aporte", "amount": Dec(2000)}],
    )
    # preços NÃO ajustados: antes do desdobramento 20, depois 10
    px = {"ABCD3": {days[0]: Dec(20), days[1]: Dec(20), days[2]: Dec(10), days[3]: Dec(10), days[4]: Dec(10)}}
    out = daily_values(book, px, {}, {}, days)
    vals = [r["valor"] for r in out["serie"]]
    assert vals[:3] == [Dec(2000), Dec(2000), Dec(2000)]     # evento não gera ganho
    assert vals[3] == Dec(2050)                               # provento pago uma vez (100 × 0,50)
    assert vals[4] == Dec(2050)
    assert out["proventos"] == Dec(50)


# 8 ─ poupança
RATES = {dia(-299): Dec("0.5"), dia(-268): Dec("0.6"), dia(-289): Dec("0.55")}


def test_8_savings_rules():
    # resgate total antes do 1º aniversário: nada creditado
    r = savings_balance([{"date": dia(-299), "kind": "aporte", "amount": Dec(1000)},
                         {"date": dia(-273), "kind": "resgate", "amount": Dec(1000)}], RATES, dia(-258))
    assert r["saldo"] == 0 and r["rendimentos"] == 0
    # aniversário credita o fator oficial do ciclo
    r = savings_balance([{"date": dia(-299), "kind": "aporte", "amount": Dec(1000)}], RATES, dia(-268))
    assert r["saldo"] == Dec("1005") and r["proximo_aniversario"] == dia(-240)
    # resgate parcial perde o ciclo só da parte retirada
    r = savings_balance([{"date": dia(-299), "kind": "aporte", "amount": Dec(1000)},
                         {"date": dia(-273), "kind": "resgate", "amount": Dec(400)}], RATES, dia(-268))
    assert r["saldo"] == Dec("603")
    # vários aportes, cada um com seu aniversário
    r = savings_balance([{"date": dia(-299), "kind": "aporte", "amount": Dec(1000)},
                         {"date": dia(-289), "kind": "aporte", "amount": Dec(500)}], RATES, dia(-258))
    assert r["saldo"] == Dec("1005") + Dec("502.75")
    # taxa ausente: cobertura parcial, sem assumir zero como dado
    r = savings_balance([{"date": dia(-299), "kind": "aporte", "amount": Dec(1000)}], RATES, dia(-209))
    assert r["cobertura"] == "parcial" and dia(-240) in r["datas_base_sem_taxa"]
    # dia 31 aniversaria no dia 1
    r = savings_balance([{"date": dia(-278), "kind": "aporte", "amount": Dec(100)}], {dia(-277): Dec(1)}, dia(-249))
    assert r["saldo"] == Dec(101)
    # resgate maior que o saldo
    with pytest.raises(FixedIncomeError):
        savings_balance([{"date": dia(-299), "kind": "aporte", "amount": Dec(10)},
                         {"date": dia(-298), "kind": "resgate", "amount": Dec(11)}], RATES, dia(-277))
    # regra: Selic > 8,5% → 0,5% a.m. com TR zero
    assert poupanca_rate_rule(13.75, 0) == Dec("0.5")
    assert poupanca_rate_rule(6, 0) < Dec("0.5")


# 9 ─ CDB
def test_9_cdb():
    start = dia(-304)
    end = start
    n = 0
    while n < 252:            # 252 dias úteis depois da aplicação
        if business_days_between(start, end + timedelta(days=1)) > n:
            n = business_days_between(start, end + timedelta(days=1))
        end += timedelta(days=1)
    assert business_days_between(start, end) == 252
    assert prefixado(1000, 10, start, end, "du252") == Dec("1100")
    # 110% do CDI com dois dias de 0,1%
    assert cdi_factor([Dec("0.1"), Dec("0.1")], 110) == Dec("1.0011") ** 2
    cdi = {dia(-304): Dec("0.1"), dia(-303): Dec("0.1")}
    c = Cdb(dia(-304), Dec(1000), "pos_cdi", Dec(110), dia(-157), liquidity="diaria")
    r = cdb_value(c, dia(-302), cdi)
    assert r["saldo"] == Dec("1002.20121") and r["cobertura"] == "completa"
    # sem série a partir de 07/01: cobertura parcial
    r = cdb_value(c, dia(-300), cdi)
    assert r["cobertura"] == "parcial" and r["ate"] == dia(-302)
    with pytest.raises(FixedIncomeError):
        cdb_value(c, dia(-300), None)
    # vencimento encerra a acumulação
    cv = Cdb(dia(-304), Dec(1000), "pos_cdi", Dec(100), dia(-303))
    r = cdb_value(cv, dia(-249), cdi)
    assert r["status"] == "vencido" and r["saldo"] == Dec("1001")
    # carência e liquidez
    cg = Cdb(dia(-304), Dec(1000), "pos_cdi", Dec(100), dia(-157), grace_until=dia(-249),
             liquidity="diaria", redemptions=[(dia(-303), Dec(100))])
    with pytest.raises(FixedIncomeError):
        cdb_value(cg, dia(-302), cdi)
    cl = Cdb(dia(-304), Dec(1000), "pos_cdi", Dec(100), dia(-157), redemptions=[(dia(-303), Dec(100))])
    with pytest.raises(FixedIncomeError):
        cdb_value(cl, dia(-302), cdi)


# 10 ─ CDI de referência
def test_10_cdi_reference():
    series = [(dia(-304), Dec("0.1")), (dia(-303), Dec("0.1")), (dia(-302), Dec("0.1"))]
    idx = cdi_index(series, dia(-304), dia(-302), base=Dec(1))
    assert idx[-1][1] == Dec("1.001") ** 2
    assert relative_to_cdi(Dec("0.02"), Dec(0)) is None
    assert relative_to_cdi(Dec("0.02"), Dec("0.01")) == Dec(200)
    # CDI de referência não entra no patrimônio real
    book = Book(cash_flows=[{"date": dia(-304), "kind": "aporte", "amount": Dec(1000)}])
    out = daily_values(book, {}, dict(series), {}, [x for x, _ in series])
    assert [r["valor"] for r in out["serie"]] == [Dec(1000)] * 3


# 11 ─ simulação por pesos
def test_11_weights_simulation():
    days = [dia(-304), dia(-303)]
    series = {"acao:A": {days[0]: Dec(10), days[1]: Dec(11)}, "acao:B": {days[0]: Dec(20), days[1]: Dec(19)}}
    w = [{"key": "acao:A", "kind": "acao", "weight": 60}, {"key": "acao:B", "kind": "acao", "weight": 40}]
    r = simulate(10000, w, series, days)
    assert r["valores"][-1][1] == Dec(10400)
    assert r["valores"][-1][1] / Dec(10000) - 1 == Dec("0.04")
    # saldo residual com quantidades inteiras
    series2 = {"acao:A": {days[0]: Dec(7), days[1]: Dec(7)}}
    r = simulate(100, [{"key": "acao:A", "kind": "acao", "weight": 100}], series2, days)
    assert r["quantidades"]["acao:A"] == 14 and r["caixa_residual"] == Dec(2)
    r = simulate(100, [{"key": "acao:A", "kind": "acao", "weight": 100}], series2, days, mode="teorico")
    assert r["caixa_residual"] == 0 and r["negociavel"] is False
    # mudança de pesos muda o resultado
    w2 = [{"key": "acao:A", "kind": "acao", "weight": 50}, {"key": "caixa", "kind": "caixa", "weight": 50}]
    assert simulate(10000, w2, series, days)["valores"][-1][1] == Dec(10500)
    # movimentação interna (compra com caixa já aportado) não é fluxo externo
    book = Book(instruments={1: {"ticker": "A"}}, trades={1: [buy(days[0], 100, 10)]},
                cash_flows=[{"date": days[0], "kind": "aporte", "amount": Dec(1000)}])
    out = daily_values(book, {"A": {days[0]: Dec(10), days[1]: Dec(11)}}, {}, {}, days)
    assert [r["fluxo"] for r in out["serie"]] == [Dec(1000), 0]
    assert out["serie"][-1]["valor"] == Dec(1100)


# 12 ─ drawdown e TWR com aporte
def test_12_drawdown_and_twr():
    vals = [(dia(-304 + i), Dec(v)) for i, v in enumerate([100, 120, 90, 110])]
    s = summary(vals)
    assert s["max_drawdown"] == Dec("-0.25")
    assert s["retorno"] == Dec("0.1")
    flows = {dia(-303): Dec(50)}
    vals2 = [(dia(-304), Dec(100)), (dia(-303), Dec(150))]
    r = twr_returns(vals2, flows)
    assert r[1][1] == 0
    assert summary(vals2, flows)["retorno"] == 0


# 13 ─ erros
def test_13_errors():
    with pytest.raises(SimulationError):
        validate_weights([{"weight": -10}, {"weight": 110}])
    with pytest.raises(SimulationError):
        validate_weights([{"weight": 50}])
    with pytest.raises(LedgerError):
        replay([buy(dia(-304), 10, 10), sell(dia(-303), 11, 10)])
    with pytest.raises(LedgerError):
        replay([buy(dia(-304), 10, 10, -1)])
    with pytest.raises(LedgerError):
        replay([buy(dia(-304), 10, 0)])
    with pytest.raises(LedgerError):
        replay([Trade(dia(-304), "compra", 1.5, Dec(10))])
    # série constante: sem volatilidade de excesso -> Sharpe N/D, sem divisão por zero
    flat = [(dia(-304 + i), Dec(100)) for i in range(5)]
    s = summary(flat, rf_daily={x: Dec(0) for x, _ in flat})
    assert s["volatilidade"] == 0 and s["sharpe"] is None
    # falta de histórico
    s = summary([(dia(-304), Dec(100))])
    assert s["retorno"] is None and "retorno" in s["why"]
    # correlação exige amostra
    short = [(dia(-304 + i), Dec("0.01")) for i in range(5)]
    assert correlation(short, short) is None
    # índice base 100 e drawdown
    idx = index_from_returns([(dia(-304), None), (dia(-303), Dec("0.1"))])
    assert idx[-1][1] == Dec(110)
    assert drawdowns(idx)[-1][1] == 0
