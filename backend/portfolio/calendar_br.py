"""Calendário de dias úteis nacionais (feriados bancários nacionais calculados).

Usado para contar dias úteis do CDB prefixado e conferir buracos na série do CDI.
Feriados: 1/1, Carnaval (seg e ter), Sexta-feira Santa, 21/4, 1/5, Corpus Christi,
7/9, 12/10, 2/11, 15/11, 20/11 (nacional a partir de 2024) e 25/12.
Quando houver série oficial do CDI no período, ela é a referência de dias úteis.
"""
from __future__ import annotations

from datetime import date, timedelta
from functools import lru_cache


def _easter(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return date(y, month, day)


@lru_cache(maxsize=None)
def holidays(y: int) -> frozenset[date]:
    e = _easter(y)
    fixed = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 25)]
    if y >= 2024:
        fixed.append((11, 20))
    days = {date(y, m, d) for m, d in fixed}
    days |= {e - timedelta(days=48), e - timedelta(days=47), e - timedelta(days=2), e + timedelta(days=60)}
    return frozenset(days)


def is_business_day(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year)


def business_days_between(start: date, end: date) -> int:
    """Dias úteis em [start, end): o dia da aplicação conta, o do vencimento não."""
    n, d = 0, start
    while d < end:
        if is_business_day(d):
            n += 1
        d += timedelta(days=1)
    return n


def business_days(start: date, end: date) -> list[date]:
    out, d = [], start
    while d <= end:
        if is_business_day(d):
            out.append(d)
        d += timedelta(days=1)
    return out
