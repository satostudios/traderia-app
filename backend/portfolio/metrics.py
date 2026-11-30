"""Métricas de desempenho.

- Retorno com fluxos externos: TWR diário, r_t = (V_t − F_t) / V_{t−1} − 1, com o
  fluxo F_t considerado no FIM do dia t (o dinheiro que entra no dia não rende nele).
- Base 100 encadeada pelos retornos.
- Anualização só com pelo menos 1 ano de dados: (1 + r)^(252/n) − 1, n = retornos diários.
- Volatilidade: desvio padrão amostral dos retornos diários × √252.
- Sharpe: média do excesso diário sobre o CDI do mesmo dia / desvio do excesso × √252.
- Correlação de Pearson só com 20 retornos alinhados ou mais.
Valores indisponíveis voltam None com o motivo em `why`.
"""
from __future__ import annotations

import math
import statistics
from datetime import date
from decimal import Decimal

from .num import D, HUNDRED, ONE, ZERO, precise

MIN_CORR = 20
TRADING_DAYS = 252


@precise
def twr_returns(values: list[tuple[date, Decimal]], flows: dict[date, Decimal] | None = None) -> list[tuple[date, Decimal | None]]:
    """Retornos diários pelo método do tempo. O primeiro dia (e dias após V=0) não têm retorno."""
    flows = flows or {}
    out: list[tuple[date, Decimal | None]] = []
    prev = None
    for d, v in values:
        if v is None:
            out.append((d, None))
            prev = None
            continue
        v = D(v)
        if prev is None or prev <= 0:
            out.append((d, None))
        else:
            out.append((d, (v - D(flows.get(d, ZERO))) / prev - ONE))
        prev = v
    return out


@precise
def index_from_returns(returns: list[tuple[date, Decimal | None]], base=HUNDRED) -> list[tuple[date, Decimal | None]]:
    level = None
    out = []
    for d, r in returns:
        if level is None:
            level = D(base)
        elif r is not None:
            level *= ONE + r
        out.append((d, level))
    return out


@precise
def drawdowns(index: list[tuple[date, Decimal | None]]) -> list[tuple[date, Decimal | None]]:
    peak = None
    out = []
    for d, v in index:
        if v is None:
            out.append((d, None))
            continue
        peak = v if peak is None or v > peak else peak
        out.append((d, v / peak - ONE))
    return out


def _f(xs):
    return [float(x) for x in xs]


@precise
def summary(values: list[tuple[date, Decimal]], flows: dict[date, Decimal] | None = None,
            rf_daily: dict[date, Decimal] | None = None, bench_return: Decimal | None = None) -> dict:
    """Métricas de uma série. rf_daily: CDI do dia em % ao dia (para o Sharpe)."""
    rets = twr_returns(values, flows)
    idx = index_from_returns(rets)
    dd = drawdowns(idx)
    r = [x for _, x in rets if x is not None]
    why: dict[str, str] = {}
    out: dict = {"n_retornos": len(r)}

    if not r:
        why["retorno"] = "menos de dois dias com patrimônio"
        out.update(retorno=None, anualizado=None, volatilidade=None, sharpe=None, max_drawdown=None)
        out["why"] = why
        return out

    total = idx[-1][1] / idx[0][1] - ONE
    out["retorno"] = total
    if len(r) >= TRADING_DAYS:
        out["anualizado"] = (ONE + total) ** (D(TRADING_DAYS) / D(len(r))) - ONE
    else:
        out["anualizado"] = None
        why["anualizado"] = "período menor que 1 ano"

    out["max_drawdown"] = min((x for _, x in dd if x is not None), default=None)

    if len(r) >= 2:
        sd = statistics.stdev(_f(r))
        out["volatilidade"] = D(sd * math.sqrt(TRADING_DAYS))
    else:
        out["volatilidade"] = None
        why["volatilidade"] = "poucos retornos"

    if rf_daily:
        ex = [float(x) - float(D(rf_daily[d]) / HUNDRED) for d, x in rets if x is not None and d in rf_daily]
        if len(ex) >= 2 and statistics.stdev(ex) > 0:
            out["sharpe"] = D(statistics.mean(ex) / statistics.stdev(ex) * math.sqrt(TRADING_DAYS))
        else:
            out["sharpe"] = None
            why["sharpe"] = "excesso sem variação ou poucos dados"
    else:
        out["sharpe"] = None
        why["sharpe"] = "sem série livre de risco (CDI) no período"

    if bench_return is not None:
        out["excesso_pp"] = (total - D(bench_return)) * HUNDRED
    out["why"] = why
    return out


def correlation(a: list[tuple[date, Decimal | None]], b: list[tuple[date, Decimal | None]]) -> float | None:
    """Pearson dos retornos nas datas em comum. None com menos de 20 pares ou série constante."""
    mb = {d: x for d, x in b if x is not None}
    pairs = [(float(x), float(mb[d])) for d, x in a if x is not None and d in mb]
    if len(pairs) < MIN_CORR:
        return None
    xs, ys = zip(*pairs)
    if statistics.pstdev(xs) == 0 or statistics.pstdev(ys) == 0:
        return None
    return statistics.correlation(xs, ys)
