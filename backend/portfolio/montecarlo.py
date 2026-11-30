"""Projeção educacional de Monte Carlo para carteiras.

- `padrao`: bootstrap de blocos de 21 retornos diários TWR observados na carteira.
- `personalizado`: lognormal com retorno e volatilidade anuais informados pelo usuário.
- Aportes entram ao fim de cada mês projetado; a semente é explícita e reproduzível.

Nada aqui recomenda investimento: a saída é uma distribuição hipotética, em reais brutos.
"""
from __future__ import annotations

import calendar
import math
import random
import statistics
from datetime import date, timedelta
from decimal import Decimal

from .num import D, ZERO, money, s as dec_str
from .simulation import SimulationError

BLOCK_DAYS = 21
TRADING_DAYS = 252
MIN_HISTORICAL_RETURNS = 20
MAX_SHOCK = 5.0                    # limits log shock to avoid overflow in extreme paths
PERCENTILES = [
    (0.10, "p10", "P10 — 1 em 10 cenários fica abaixo"),
    (0.25, "p25", "P25 — cenário desfavorável"),
    (0.50, "p50", "P50 — mediana"),
    (0.75, "p75", "P75 — cenário favorável"),
    (0.90, "p90", "P90 — 1 em 10 cenários fica acima"),
]

AVISOS = [
    "Simulação hipotética educacional: não é produto, contrato, previsão ou recomendação de investimento.",
    "Rentabilidade passada não garante resultado futuro; o modo padrão reamostra o histórico da carteira.",
    "Valores brutos: não descontam impostos, custos, inflação, risco de crédito ou risco de liquidez.",
    "O aporte mensal entra ao fim de cada mês projetado e pressupõe disponibilidade de caixa.",
]


def _add_months(d: date, months: int) -> date:
    total = d.year * 12 + d.month - 1 + months
    year, month = divmod(total, 12)
    month += 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def _month_ends(start: date, years: int) -> list[date]:
    """Último dia útil de cada mês projetado, do mês seguinte a `start` até `years` anos."""
    from .calendar_br import business_days

    # termina no último dia do mês que completa `years` anos (não no aniversário,
    # para não incluir um 13º mês quando a projeção começa no início do mês)
    fim = _add_months(date(start.year, start.month, 1), years * 12) - timedelta(days=1)
    days = business_days(start + timedelta(days=1), fim)
    ends: dict[tuple[int, int], date] = {}
    for d in days:
        ends[(d.year, d.month)] = d
    return [ends[k] for k in sorted(ends)]


def _logs(returns: list[tuple[date, Decimal]]) -> list[float]:
    out = []
    for _, r in returns:
        if r is None:
            continue
        x = 1.0 + float(r)
        out.append(math.log(max(x, 1e-6)))
    return out


def _quantile(sorted_values: list[float], q: float) -> float:
    """Interpolação linear entre os dois valores vizinhos (equivalente ao percentil comum)."""
    if not sorted_values:
        return 0.0
    pos = (len(sorted_values) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return sorted_values[lo]
    frac = pos - lo
    return sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac


def _clamp(shock: float) -> float:
    return max(-MAX_SHOCK, min(MAX_SHOCK, shock))


def simulate_monte_carlo(
    historical_returns: list[tuple[date, Decimal]] | None,
    *,
    capital: Decimal,
    aporte_mensal: Decimal = ZERO,
    anos: int = 5,
    simulacoes: int = 1000,
    semente: int = 20261130,
    modo: str = "padrao",
    retorno_anual_pct: Decimal | None = None,
    volatilidade_anual_pct: Decimal | None = None,
    meta: Decimal | None = None,
    hoje: date | None = None,
) -> dict:
    """Devolve faixas de percentis, estatísticas e premissas resolvidas."""
    capital = D(capital)
    aporte = D(aporte_mensal)
    if capital <= ZERO:
        raise SimulationError("capital inicial deve ser maior que zero")
    if aporte < ZERO:
        raise SimulationError("aporte mensal não pode ser negativo")
    if not 1 <= anos <= 20:
        raise SimulationError("o horizonte deve estar entre 1 e 20 anos")
    if not 100 <= simulacoes <= 2000:
        raise SimulationError("simule entre 100 e 2000 trajetórias")
    if semente < 0:
        raise SimulationError("semente não pode ser negativa")
    if meta is not None and D(meta) <= ZERO:
        raise SimulationError("meta deve ser maior que zero")
    if modo not in ("padrao", "personalizado"):
        raise SimulationError("modo inválido: use padrao ou personalizado")

    logs = _logs(historical_returns or [])
    if modo == "padrao" and len(logs) < MIN_HISTORICAL_RETURNS:
        raise SimulationError(
            f"histórico insuficiente: são necessários pelo menos {MIN_HISTORICAL_RETURNS} retornos diários; "
            "use o modo personalizado"
        )
    if modo == "personalizado":
        if retorno_anual_pct is None or volatilidade_anual_pct is None:
            raise SimulationError("informe retorno e volatilidade anuais no modo personalizado")
        retorno_pct = D(retorno_anual_pct)
        vol_pct = D(volatilidade_anual_pct)
        if not -50 <= retorno_pct <= 100:
            raise SimulationError("retorno anual deve estar entre -50% e 100%")
        if not ZERO <= vol_pct <= 100:
            raise SimulationError("volatilidade anual deve estar entre 0% e 100%")
        mu_log = math.log1p(float(retorno_pct) / 100.0)
        sigma = float(vol_pct) / 100.0
    else:
        daily_mu = statistics.fmean(logs)
        daily_sigma = statistics.stdev(logs) if len(logs) > 1 else 0.0
        mu_log = daily_mu * TRADING_DAYS
        sigma = daily_sigma * math.sqrt(TRADING_DAYS)
        retorno_pct = D(math.expm1(mu_log) * 100.0)
        vol_pct = D(sigma * 100.0)

    dates = _month_ends(hoje or date.today(), anos)
    rng = random.Random(semente)
    aporte_f = float(aporte)
    paths: list[list[float]] = []

    if modo == "padrao":
        monthly_mu = monthly_sigma = 0.0
        for _ in range(simulacoes):
            valor = float(capital)
            path = []
            for _mes in dates:
                inicio = rng.randrange(len(logs))
                bloco = logs[inicio:inicio + BLOCK_DAYS]
                if len(bloco) < BLOCK_DAYS:
                    bloco += logs[:BLOCK_DAYS - len(bloco)]
                shock = _clamp(sum(bloco))
                valor = valor * math.exp(shock) + aporte_f
                path.append(valor)
            paths.append(path)
    else:
        monthly_mu = mu_log / 12.0
        monthly_sigma = sigma / math.sqrt(12.0)
        for _ in range(simulacoes):
            valor = float(capital)
            path = []
            for _mes in dates:
                z = rng.gauss(0.0, 1.0)
                shock = _clamp(monthly_mu - 0.5 * monthly_sigma ** 2 + monthly_sigma * z)
                valor = valor * math.exp(shock) + aporte_f
                path.append(valor)
            paths.append(path)

    linhas = []
    percentile_by_month: dict[str, list[float]] = {key: [] for _, key, _ in PERCENTILES}
    for i in range(len(dates)):
        column = sorted(path[i] for path in paths)
        for q, key, _nome in PERCENTILES:
            percentile_by_month[key].append(_quantile(column, q))
    for _q, key, nome in PERCENTILES:
        linhas.append({
            "id": key,
            "nome": nome,
            "points": [{"data": d.isoformat(), "valor": money(D(v))}
                       for d, v in zip(dates, percentile_by_month[key])],
        })

    finals = sorted(path[-1] for path in paths)
    meta_f = float(meta) if meta is not None else None
    final = lambda q: money(D(_quantile(finals, q)))
    stats = {
        "final_p10": final(0.10),
        "final_p25": final(0.25),
        "final_p50": final(0.50),
        "final_p75": final(0.75),
        "final_p90": final(0.90),
        "minimo": money(D(finals[0])),
        "maximo": money(D(finals[-1])),
        "total_aportado": money(D(capital) + D(aporte) * len(dates)),
        "probabilidade_meta": dec_str(D(sum(1 for v in finals if meta_f is not None and v >= meta_f) / simulacoes))
        if meta_f is not None else None,
    }

    return {
        "estado": "ok",
        "linhas": linhas,
        "estatisticas": stats,
        "parametros": {
            "modo": modo,
            "metodo": "bootstrap de blocos de 21 dias úteis" if modo == "padrao" else "lognormal (movimento browniano geométrico)",
            "anos": anos,
            "simulacoes": simulacoes,
            "semente": semente,
            "capital": money(capital),
            "aporte_mensal": money(aporte),
            "retorno_anual_pct": dec_str(retorno_pct),
            "volatilidade_anual_pct": dec_str(vol_pct),
            "meta": money(D(meta)) if meta is not None else None,
            "aporte_no_fim_do_mes": True,
        },
        "periodo_historico": {
            "inicio": historical_returns[0][0].isoformat() if historical_returns else None,
            "fim": historical_returns[-1][0].isoformat() if historical_returns else None,
            "n_retornos": len(logs),
        },
        "avisos": list(AVISOS),
    }
