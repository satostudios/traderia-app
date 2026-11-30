"""Patrimônio diário de uma carteira de registro.

Patrimônio = ações (quantidade do dia × fechamento NÃO ajustado) + poupança +
CDB (curva bruta) + caixa. Frações pendentes de eventos ficam fora do patrimônio
e aparecem à parte, pelo custo.

Caixa (um único caixa por carteira, nada é contado duas vezes):
  + aportes, vendas, proventos pagos, liquidação de frações, resgates de CDB e
    poupança, CDB que venceu (valor bruto na data do vencimento)
  − retiradas, compras, aplicações em CDB e depósitos na poupança
Se uma compra/aplicação deixar o caixa negativo, a diferença vira "aporte
automático" naquele dia (fluxo externo), para não inventar retorno. Isso
aparece na tela; quem quiser precisão registra os aportes.

Movimentos em dia não útil entram no próximo dia útil do calendário.
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from .calendar_br import is_business_day
from .equity import CorporateEvent, FractionSettlement, Trade, replay
from .fixed_income import savings_balance
from .num import D, HUNDRED, ONE, ZERO, precise


@dataclass
class CdbSpec:
    id: object
    label: str
    start: date
    principal: Decimal
    rate_type: str
    rate: Decimal
    maturity: date
    day_count: str = "du252"
    redemptions: list[tuple[date, Decimal]] = field(default_factory=list)


@dataclass
class Book:
    instruments: dict = field(default_factory=dict)       # iid -> {"ticker": "PETR4", ...}
    trades: dict = field(default_factory=dict)            # iid -> [Trade]
    events: dict = field(default_factory=dict)            # iid -> [CorporateEvent]
    settlements: dict = field(default_factory=dict)       # iid -> [FractionSettlement]
    incomes: list = field(default_factory=list)           # [{"iid","kind","record_date","pay_date","per_share","eligible_qty","net_amount"}]
    cash_flows: list = field(default_factory=list)        # [{"date","kind":"aporte"|"retirada","amount"}]
    savings: list = field(default_factory=list)           # [{"id","label","movements":[...]}]
    cdbs: list = field(default_factory=list)              # [CdbSpec]


def _snap(d: date, days: list[date]) -> date | None:
    i = bisect.bisect_left(days, d)
    return days[i] if i < len(days) else None


@precise
def cdb_curve(c: CdbSpec, until: date, cdi: dict[date, Decimal]) -> tuple[dict[date, Decimal], list[date]]:
    """Fator acumulado do CDB em cada dia corrido de start até min(until, vencimento). Incremental."""
    end = min(until, c.maturity)
    factors: dict[date, Decimal] = {}
    missing: list[date] = []
    f = ONE
    du = 0
    x = c.start
    r = D(c.rate) / HUNDRED
    while x <= end:
        if c.rate_type == "pre":
            if c.day_count == "du252":
                f = (ONE + r) ** (D(du) / D(252))
            else:
                base = 365 if c.day_count == "dc365" else 360
                f = (ONE + r) ** (D((x - c.start).days) / D(base))
        factors[x] = f
        # avança para o próximo dia: o DI de x rende de x para x+1
        if c.rate_type == "pos_cdi":
            if x in cdi:
                f *= ONE + r * D(cdi[x]) / HUNDRED
            elif is_business_day(x):
                missing.append(x)
        if is_business_day(x):
            du += 1
        x += timedelta(days=1)
    return factors, missing


@precise
def daily_values(book: Book, prices: dict[str, dict[date, Decimal]], cdi: dict[date, Decimal],
                 poup: dict[date, Decimal], days: list[date], as_of: date | None = None) -> dict:
    if not days:
        # Período sem pregão (ex.: só movimentos em fim de semana). Ainda assim
        # as posições e os fluxos até `as_of` existem e precisam ser devolvidos
        # no mesmo formato de um dia normal, senão quem consome o resumo quebra.
        last = as_of or date.today()
        positions: dict = {}
        spent = ZERO
        for iid, trades in book.trades.items():
            positions[iid] = replay(
                trades, book.events.get(iid, []), book.settlements.get(iid, []), as_of=last
            )
            for t in trades:
                if t.date > last:
                    continue
                gross = t.quantity * D(t.price)
                spent += gross + D(t.costs) if t.side == "compra" else -(gross - D(t.costs))
            for st in book.settlements.get(iid, []):
                if st.date <= last:
                    spent -= D(st.amount)
        for c in book.cdbs:
            if c.start <= last:
                spent += D(c.principal)
            for rd, amt in c.redemptions:
                if rd <= last:
                    spent -= D(amt)
        for acc in book.savings:
            for m in acc["movements"]:
                if m["date"] <= last:
                    spent += -D(m["amount"]) if m["kind"] == "aporte" else D(m["amount"])

        ext_in = sum((D(cf["amount"]) for cf in book.cash_flows
                      if cf["kind"] == "aporte" and cf["date"] <= last), ZERO)
        ext_out = sum((D(cf["amount"]) for cf in book.cash_flows
                       if cf["kind"] == "retirada" and cf["date"] <= last), ZERO)
        income_total = ZERO
        for inc in book.incomes:
            if inc["pay_date"] > last:
                continue
            if inc.get("net_amount") is not None:
                amount = D(inc["net_amount"])
            else:
                q = inc.get("eligible_qty")
                if q is None:
                    pos = positions.get(inc["iid"])
                    q = pos.quantity if pos else 0
                amount = D(inc["per_share"]) * q
            income_total += amount
        implicit_total = max(ZERO, spent - ext_in + ext_out - income_total)
        return {
            "serie": [],
            "posicoes": positions,
            "aportes": ext_in + implicit_total,
            "aporte_automatico": implicit_total,
            "retiradas": ext_out,
            "proventos": income_total,
            "avisos": [f"Sem dias úteis até {last.isoformat()}; movimentos entram no próximo pregão."],
        }
    first, last = days[0], days[-1]
    warnings: list[str] = []
    cash_delta: dict[date, Decimal] = {}
    ext_flow: dict[date, Decimal] = {}

    def add(d: date, amount: Decimal, external: bool = False):
        day = first if d < first else _snap(d, days)
        if day is None:
            return
        cash_delta[day] = cash_delta.get(day, ZERO) + amount
        if external:
            ext_flow[day] = ext_flow.get(day, ZERO) + amount

    # caixa: fluxos externos
    for cf in book.cash_flows:
        a = D(cf["amount"])
        add(cf["date"], a if cf["kind"] == "aporte" else -a, external=True)

    # ações: posições por dia (escada de quantidades) e efeitos no caixa
    ladders: dict = {}
    positions: dict = {}
    for iid, trades in book.trades.items():
        evs = book.events.get(iid, [])
        sts = book.settlements.get(iid, [])
        pos = replay(trades, evs, sts, as_of=last)
        positions[iid] = pos
        ladder = [(s["date"], s["qtd_final"]) for s in pos.steps if "qtd_final" in s]
        ladders[iid] = ladder
        for t in trades:
            if t.date > last:
                continue
            gross = t.quantity * D(t.price)
            add(t.date, -(gross + D(t.costs)) if t.side == "compra" else gross - D(t.costs))
        for st in sts:
            if st.date <= last:
                add(st.date, D(st.amount))

    def qty_on(iid, d: date) -> int:
        lad = ladders.get(iid) or []
        q = 0
        for sd, qq in lad:
            if sd <= d:
                q = qq
            else:
                break
        return q

    income_total = ZERO
    for inc in book.incomes:
        if inc["pay_date"] > last:
            continue
        if inc.get("net_amount") is not None:
            amount = D(inc["net_amount"])
        else:
            q = inc.get("eligible_qty")
            q = q if q is not None else qty_on(inc["iid"], inc["record_date"])
            amount = D(inc["per_share"]) * q
        income_total += amount
        add(inc["pay_date"], amount)

    # CDB: curvas, aplicações, resgates e vencimento
    curves = {}
    for c in book.cdbs:
        factors, missing = cdb_curve(c, last, cdi)
        curves[c.id] = factors
        if missing:
            warnings.append(f"CDB {c.label}: faltam {len(missing)} dia(s) de CDI a partir de {missing[0].isoformat()}")
        add(c.start, -D(c.principal))
        for rd, amt in c.redemptions:
            add(rd, D(amt))
        if c.maturity <= last:
            units = D(c.principal)
            for rd, amt in sorted(c.redemptions):
                if rd < c.maturity and rd in factors:
                    units -= D(amt) / factors[rd]
            fm = factors.get(c.maturity)
            if fm is not None and units > 0:
                add(c.maturity, units * fm)

    # poupança: depósitos e resgates mexem no caixa
    for acc in book.savings:
        for m in acc["movements"]:
            a = D(m["amount"])
            add(m["date"], -a if m["kind"] == "aporte" else a)

    serie = []
    cash = ZERO
    implicit_total = ZERO
    last_px: dict[str, Decimal] = {}
    stale_days = 0
    sav_cache: dict = {}
    for d in days:
        cash += cash_delta.get(d, ZERO)
        flow = ext_flow.get(d, ZERO)
        implicit = ZERO
        if cash < 0:
            implicit = -cash
            cash = ZERO
            implicit_total += implicit
            flow += implicit

        eq = ZERO
        unknown = False
        for iid, inst in book.instruments.items():
            q = qty_on(iid, d)
            if not q:
                continue
            p = prices.get(inst["ticker"], {}).get(d)
            if p is None:
                p = last_px.get(inst["ticker"])
                if p is None:
                    unknown = True
                    continue
                stale_days += 1
            last_px[inst["ticker"]] = p
            eq += q * D(p)

        sav = ZERO
        for acc in book.savings:
            st = sav_cache.get(acc["id"])
            moved = any(st and st["upto"] < m["date"] <= d for m in acc["movements"])
            if st is None or moved or (st["next"] and d >= st["next"]):
                r = savings_balance(acc["movements"], poup, d)
                st = {"upto": d, "next": r["proximo_aniversario"], "saldo": r["saldo"], "parcial": r["cobertura"] == "parcial"}
                sav_cache[acc["id"]] = st
            sav += st["saldo"]

        cdbv = ZERO
        for c in book.cdbs:
            if d < c.start or d >= c.maturity:
                continue
            f = curves[c.id].get(d)
            units = D(c.principal)
            for rd, amt in sorted(c.redemptions):
                if rd <= d and rd in curves[c.id]:
                    units -= D(amt) / curves[c.id][rd]
            cdbv += units * f

        total = None if unknown else eq + sav + cdbv + cash
        serie.append({"date": d, "valor": total, "acoes": eq, "poupanca": sav, "cdb": cdbv, "caixa": cash,
                      "fluxo": flow, "aporte_automatico": implicit})

    if implicit_total:
        warnings.append("Algumas compras/aplicações foram cobertas por aporte automático (registre os aportes para mais precisão).")
    if stale_days:
        warnings.append(f"{stale_days} valor(es) de ação usaram o último fechamento disponível (dia sem pregão na fonte).")
    if any(v.get("parcial") for v in sav_cache.values()):
        warnings.append("Poupança com taxa oficial ausente em algum ciclo: saldo parcial.")

    ext_in = sum((D(cf["amount"]) for cf in book.cash_flows if cf["kind"] == "aporte" and cf["date"] <= last), ZERO)
    ext_out = sum((D(cf["amount"]) for cf in book.cash_flows if cf["kind"] == "retirada" and cf["date"] <= last), ZERO)
    return {
        "serie": serie,
        "posicoes": positions,
        "aportes": ext_in + implicit_total,
        "aporte_automatico": implicit_total,
        "retiradas": ext_out,
        "proventos": income_total,
        "avisos": warnings,
    }
