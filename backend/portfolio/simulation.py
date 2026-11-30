"""Carteira simulada por capital e pesos (buy and hold).

- Pesos >= 0 somando 100% (caixa incluído). Sem aportes nem rebalanceamento.
- Começa na primeira data comum em que todos os ativos têm preço/valor.
- Ações: modo "inteiro" (padrão) compra quantidades inteiras e o que sobra vai
  para o caixa; modo "teorico" permite frações e é rotulado como NÃO NEGOCIÁVEL.
- Renda fixa simulada (CDB pré, CDB % do CDI, poupança) usa índice base 1 na
  data inicial. Caixa não rende.
"""
from __future__ import annotations

from datetime import date
from decimal import ROUND_FLOOR, Decimal

from .num import D, HUNDRED, ZERO, precise


class SimulationError(ValueError):
    pass


def validate_weights(weights: list[dict]) -> None:
    if not weights:
        raise SimulationError("informe ao menos um ativo")
    total = ZERO
    for w in weights:
        v = D(w["weight"])
        if v < 0:
            raise SimulationError("pesos não podem ser negativos")
        total += v
    if abs(total - HUNDRED) > D("0.0001"):
        raise SimulationError(f"os pesos somam {total}%, precisam somar 100%")


@precise
def simulate(capital, weights: list[dict], series: dict[str, dict[date, Decimal]], days: list[date],
             mode: str = "inteiro") -> dict:
    """weights: [{"key": "acao:PETR4"|"caixa"|..., "kind": "acao"|"renda_fixa"|"caixa", "weight": 60}]
    series: key -> {data: preço (ação) ou índice (renda fixa)}. days: calendário ordenado.
    """
    validate_weights(weights)
    capital = D(capital)
    if capital <= 0:
        raise SimulationError("capital deve ser positivo")
    keys = [w["key"] for w in weights if w["kind"] != "caixa" and D(w["weight"]) > 0]
    start = next((d for d in days if all(d in series.get(k, {}) for k in keys)), None)
    if start is None:
        raise SimulationError("não há data comum com dados para todos os ativos")

    holdings: dict[str, Decimal] = {}
    cash = ZERO
    for w in weights:
        alloc = capital * D(w["weight"]) / HUNDRED
        if w["kind"] == "caixa" or alloc == 0:
            cash += alloc
            continue
        px = D(series[w["key"]][start])
        if w["kind"] == "acao" and mode == "inteiro":
            q = (alloc / px).to_integral_value(rounding=ROUND_FLOOR)
        else:
            q = alloc / px
        holdings[w["key"]] = q
        cash += alloc - q * px

    last: dict[str, Decimal] = {}
    values = []
    stale: dict[str, int] = {}
    for d in days:
        if d < start:
            continue
        v = cash
        for k, q in holdings.items():
            p = series[k].get(d)
            if p is None:
                p = last.get(k)
                stale[k] = stale.get(k, 0) + 1
            last[k] = p
            v += q * D(p)
        values.append((d, v))
    return {
        "inicio": start,
        "quantidades": holdings,
        "caixa_residual": cash,
        "valores": values,
        "modo": mode,
        "negociavel": mode == "inteiro",
        "dias_com_preco_repetido": stale,
    }
