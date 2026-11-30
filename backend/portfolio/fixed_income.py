"""Renda fixa: CDB (prefixado e % do CDI), série de referência do CDI e poupança.

Convenções:
- Taxa DI (série SGS 12 do Banco Central) vem em % AO DIA. O fator do dia é
  1 + taxa/100; para um CDB a P% do CDI, 1 + P/100 × taxa/100.
- O CDB rende o DI das datas d com aplicação <= d < data de avaliação/vencimento.
- Precisão decimal plena, sem truncar fatores diários; contratos que truncam
  podem diferir em centavos.
- Prefixado: (1 + taxa)^(dias/base). Base 252 conta dias úteis; 360/365, corridos.
- Valores são BRUTOS (curva contratual). Valor líquido de IR/IOF não é calculado.
- Poupança (regime atual, pessoa física): cada depósito tem o próprio aniversário;
  o rendimento do ciclo é creditado no aniversário com a taxa oficial da data-base
  do ciclo (série SGS 195). Saque antes do aniversário perde o rendimento do ciclo
  sobre a parte retirada. Depósitos nos dias 29, 30 e 31 aniversariam no dia 1.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from .calendar_br import business_days_between, is_business_day
from .num import D, HUNDRED, ONE, ZERO, precise


class FixedIncomeError(ValueError):
    pass


# ── CDI ──────────────────────────────────────────────────────────────────────

@precise
def cdi_factor(daily_rates, pct=HUNDRED) -> Decimal:
    """Produto de (1 + pct% × taxa_DI_diária). daily_rates em % ao dia."""
    f = ONE
    p = D(pct) / HUNDRED
    for r in daily_rates:
        f *= ONE + p * D(r) / HUNDRED
    return f


@precise
def cdi_index(series: list[tuple[date, Decimal]], start: date, end: date, pct=HUNDRED, base=HUNDRED) -> list[tuple[date, Decimal]]:
    """Índice base 100 do CDI (ou P% do CDI). O valor em d inclui o DI das datas < d."""
    out = []
    level = D(base)
    p = D(pct) / HUNDRED
    rates = [(d, D(r)) for d, r in series if start <= d <= end]
    for i, (d, r) in enumerate(rates):
        out.append((d, level))
        level *= ONE + p * r / HUNDRED
    # o DI do último dia publicado rende até o dia seguinte: o valor em `end` já o inclui
    if rates and rates[-1][0] < end:
        out.append((end, level))
    return out


@precise
def relative_to_cdi(portfolio_return, cdi_return) -> Decimal | None:
    """% do CDI acumulado = retorno_carteira / retorno_CDI × 100. N/D se o CDI não for positivo."""
    if portfolio_return is None or cdi_return is None:
        return None
    c = D(cdi_return)
    if c <= 0:
        return None
    return D(portfolio_return) / c * HUNDRED


# ── CDB ──────────────────────────────────────────────────────────────────────

@dataclass
class Cdb:
    start: date
    principal: Decimal
    rate_type: str                     # "pre" | "pos_cdi"
    rate: Decimal                      # % a.a. (pre) ou % do CDI (pos)
    maturity: date
    day_count: str = "du252"           # "du252" | "dc365" | "dc360"
    grace_until: date | None = None
    liquidity: str = "vencimento"      # "diaria" | "vencimento"
    redemptions: list[tuple[date, Decimal]] = field(default_factory=list)


@precise
def prefixado(principal, annual_rate_pct, start: date, end: date, day_count: str = "du252") -> Decimal:
    """Valor bruto pela curva prefixada."""
    r = D(annual_rate_pct) / HUNDRED
    if day_count == "du252":
        n, base = business_days_between(start, end), 252
    elif day_count == "dc365":
        n, base = (end - start).days, 365
    elif day_count == "dc360":
        n, base = (end - start).days, 360
    else:
        raise FixedIncomeError("base de dias desconhecida")
    return D(principal) * (ONE + r) ** (D(n) / D(base))


@precise
def cdb_value(cdb: Cdb, on: date, cdi_series: dict[date, Decimal] | None = None) -> dict:
    """Saldo bruto do CDB numa data, com resgates parciais e encerramento no vencimento.

    Resgates usam cotas: cotas = principal; valor = cotas × fator(t).
    Para CDB pós, se faltar o DI de algum dia útil, o saldo vai até o último dia
    com dado e a cobertura fica "parcial" (nada é estimado).
    """
    if D(cdb.principal) <= 0:
        raise FixedIncomeError("principal deve ser positivo")
    if cdb.maturity <= cdb.start:
        raise FixedIncomeError("vencimento deve ser depois da aplicação")
    if on < cdb.start:
        return {"saldo": ZERO, "status": "nao_iniciado", "cobertura": "completa", "ate": None}

    end = min(on, cdb.maturity)
    coverage, through = "completa", end
    missing: list[date] = []

    def factor_until(d: date) -> Decimal:
        nonlocal coverage, through
        if cdb.rate_type == "pre":
            return prefixado(ONE, cdb.rate, cdb.start, d, cdb.day_count)
        if cdb.rate_type != "pos_cdi":
            raise FixedIncomeError("tipo de taxa não suportado no MVP")
        if cdi_series is None:
            raise FixedIncomeError("série do CDI indisponível")
        rates, x = [], cdb.start
        while x < d:
            if is_business_day(x) or x in cdi_series:
                if x in cdi_series:
                    rates.append(cdi_series[x])
                elif is_business_day(x):
                    missing.append(x)
            x += timedelta(days=1)
        return cdi_factor(rates, cdb.rate)

    units = D(cdb.principal)
    redeemed = ZERO
    for rd, amount in sorted(cdb.redemptions):
        if rd > end:
            continue
        if cdb.grace_until and rd < cdb.grace_until:
            raise FixedIncomeError(f"resgate em {rd.isoformat()} antes do fim da carência ({cdb.grace_until.isoformat()})")
        if cdb.liquidity == "vencimento" and rd < cdb.maturity:
            raise FixedIncomeError("este CDB só tem liquidez no vencimento")
        f = factor_until(rd)
        value_then = units * f
        a = D(amount)
        if a > value_then + D("0.005"):
            raise FixedIncomeError("resgate maior que o saldo")
        units -= a / f
        redeemed += a

    f = factor_until(end)
    if missing:
        coverage = "parcial"
        through = missing[0]
    balance = units * f
    status = "vencido" if on >= cdb.maturity else "ativo"
    return {"saldo": balance, "fator": f, "resgatado": redeemed, "rendimento": balance + redeemed - D(cdb.principal),
            "status": status, "cobertura": coverage, "ate": through, "dias_sem_dado": len(missing)}


# ── Poupança ─────────────────────────────────────────────────────────────────

@precise
def poupanca_rate_rule(selic_meta_aa_pct, tr_month_pct) -> Decimal:
    """Regra dos depósitos a partir de 04/05/2012 (% no mês, composta com a TR).

    Meta Selic > 8,5% a.a.: 0,5% a.m.; senão 70% da meta, mensalizada.
    Referência apenas: o cálculo de saldos usa a série oficial (SGS 195).
    """
    selic = D(selic_meta_aa_pct) / HUNDRED
    tr = D(tr_month_pct) / HUNDRED
    if selic > D("0.085"):
        extra = D("0.005")
    else:
        extra = (ONE + D("0.7") * selic) ** (ONE / D(12)) - ONE
    return ((ONE + tr) * (ONE + extra) - ONE) * HUNDRED


def _anniv_day(d: date) -> tuple[int, date]:
    """Dia de aniversário e início do 1º ciclo. Depósitos em 29/30/31 começam no dia 1 seguinte."""
    if d.day <= 28:
        return d.day, d
    nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    return 1, nxt


def _add_month(d: date, day: int) -> date:
    y, m = d.year + (d.month == 12), d.month % 12 + 1
    return date(y, m, min(day, calendar.monthrange(y, m)[1]))


@dataclass
class _Deposit:
    created: date
    day: int
    cycle_start: date
    balance: Decimal
    principal: Decimal


@precise
def savings_balance(movements: list[dict], rates: dict[date, Decimal], on: date,
                    withdraw_policy: str = "mais_recente") -> dict:
    """Saldo da poupança numa data.

    movements: [{"date": date, "kind": "aporte"|"resgate", "amount": Decimal,
                 "anniversary_day": int|None}]  (anniversary_day só para saldo importado)
    rates: taxa oficial do ciclo (% no período) por data-base (data de início do ciclo).
    withdraw_policy: de qual depósito sai o resgate. Premissa declarada:
      "mais_recente" (padrão) ou "mais_antigo".
    """
    deposits: list[_Deposit] = []
    income = ZERO
    missing: list[date] = []
    credited: list[dict] = []
    frozen = False   # depois de uma taxa ausente, o saldo deixa de ser conhecido

    events = []
    for m in movements:
        if m["date"] > on:
            continue
        if D(m["amount"]) <= 0:
            raise FixedIncomeError("valor deve ser positivo")
        events.append((m["date"], 1 if m["kind"] == "aporte" else 2, m))
    events.sort(key=lambda e: (e[0], e[1]))

    def run_anniversaries(until: date):
        nonlocal income, frozen
        while True:
            due = [(dp.cycle_start, dp) for dp in deposits if dp.balance > 0 and _add_month(dp.cycle_start, dp.day) <= until]
            if not due:
                return
            due.sort(key=lambda x: _add_month(x[0], x[1].day))
            start, dp = due[0]
            anniv = _add_month(start, dp.day)
            rate = rates.get(start)
            if rate is None or frozen:
                missing.append(start)
                frozen = True
                dp.cycle_start = anniv
                continue
            gain = dp.balance * D(rate) / HUNDRED
            dp.balance += gain
            income += gain
            credited.append({"data": anniv, "data_base": start, "taxa": D(rate), "rendimento": gain})
            dp.cycle_start = anniv

    for d, kind, m in events:
        run_anniversaries(d)   # aniversário no próprio dia é creditado antes do resgate
        amount = D(m["amount"])
        if kind == 1:
            if m.get("anniversary_day"):
                day = int(m["anniversary_day"])
                if not 1 <= day <= 28:
                    raise FixedIncomeError("dia de aniversário deve estar entre 1 e 28")
                if d.day >= day:
                    last = date(d.year, d.month, day)
                else:
                    prev = date(d.year, d.month, 1) - timedelta(days=1)
                    last = date(prev.year, prev.month, day)
                deposits.append(_Deposit(d, day, last, amount, amount))
            else:
                day, start = _anniv_day(d)
                deposits.append(_Deposit(d, day, start, amount, amount))
        else:
            avail = sum((x.balance for x in deposits), ZERO)
            if amount > avail + D("0.005"):
                raise FixedIncomeError(f"resgate de {amount} em {d.isoformat()} maior que o saldo ({avail:.2f})")
            order = sorted(deposits, key=lambda x: x.created, reverse=(withdraw_policy == "mais_recente"))
            left = amount
            for dp in order:
                take = min(dp.balance, left)
                dp.balance -= take
                left -= take
                if left <= 0:
                    break
    run_anniversaries(on)

    active = [dp for dp in deposits if dp.balance > 0]
    nxt = min((_add_month(dp.cycle_start, dp.day) for dp in active), default=None)
    principal_in = sum((D(m["amount"]) for m in movements if m["kind"] == "aporte" and m["date"] <= on), ZERO)
    principal_out = sum((D(m["amount"]) for m in movements if m["kind"] == "resgate" and m["date"] <= on), ZERO)
    return {
        "saldo": sum((dp.balance for dp in deposits), ZERO),
        "rendimentos": income,
        "aportes": principal_in,
        "resgates": principal_out,
        "proximo_aniversario": nxt,
        "cobertura": "parcial" if missing else "completa",
        "datas_base_sem_taxa": sorted(set(missing)),
        "creditos": credited,
        "politica_resgate": withdraw_policy,
    }


@precise
def poupanca_reference(rates: dict[date, Decimal], start: date, days: list[date], amount=HUNDRED) -> list[tuple[date, Decimal | None]]:
    """Série de referência: um único depósito de `amount` em `start`, avaliado em cada data."""
    out = []
    for d in days:
        r = savings_balance([{"date": start, "kind": "aporte", "amount": D(amount)}], rates, d)
        out.append((d, None if r["cobertura"] == "parcial" else r["saldo"]))
    return out
