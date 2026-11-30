"""Precisão decimal do motor financeiro.

Valores monetários, fatores e quantidades usam Decimal com 40 dígitos.
Nada é arredondado no meio do cálculo; só na apresentação (`money`, `pct`).
"""
from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from functools import wraps

CTX = Context(prec=40, rounding=ROUND_HALF_EVEN)
ZERO = Decimal(0)
ONE = Decimal(1)
HUNDRED = Decimal(100)


def D(v) -> Decimal:
    """Converte para Decimal sem passar por float binário (float vira str antes)."""
    if isinstance(v, Decimal):
        return v
    if v is None:
        raise ValueError("valor ausente")
    if isinstance(v, float):
        return Decimal(repr(v))
    return Decimal(str(v))


def precise(fn):
    """Executa a função no contexto decimal de 40 dígitos."""
    @wraps(fn)
    def wrapper(*a, **kw):
        with localcontext(CTX):
            return fn(*a, **kw)
    return wrapper


def money(v: Decimal | None, places: int = 2) -> str | None:
    """Arredondamento só para exibição/serialização."""
    if v is None:
        return None
    return str(v.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN))


def s(v: Decimal | None) -> str | None:
    """Serializa Decimal sem perder precisão (até 12 casas)."""
    if v is None:
        return None
    q = v.quantize(Decimal("1e-12"), rounding=ROUND_HALF_EVEN).normalize()
    return format(q, "f")
