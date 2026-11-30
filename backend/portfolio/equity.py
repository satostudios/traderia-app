"""Ações: lotes, mercado fracionário, preço médio, eventos societários e proventos.

Convenções:
- Custo médio ponderado por quantidade, com custos diretamente atribuíveis.
- Venda parcial baixa custo pelo preço médio anterior; o preço médio não muda.
- Posição vendida (short), alavancagem e regras fiscais ficam fora do MVP.
- Eventos com data efetiva D são aplicados ANTES das operações do mesmo dia D
  (operações em D já estão nas unidades novas). Só eventos confirmados entram.
- Eventos duplicados (mesmo identificador) são aplicados uma única vez.
- Fração de ação gerada por evento vira "direito pendente" com custo
  proporcional, separado da posição, até haver liquidação registrada.
- Proventos não reduzem custo de aquisição; o direito é medido pela quantidade
  ao fim da data-base (data-com).
- O resultado é gerencial, não é apuração fiscal oficial.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_FLOOR, Decimal

from .num import D, ONE, ZERO, precise


class LedgerError(ValueError):
    """Movimentação inválida (ex.: venda acima da posição)."""


# ── lotes e mercado fracionário ──────────────────────────────────────────────

DEFAULT_LOT = 100  # premissa explícita quando o catálogo não informa o lote


def lot_at(lot_history: list[dict] | None, on: date | None = None) -> tuple[int, str]:
    """Lote padrão vigente na data. lot_history: [{"since": "AAAA-MM-DD", "size": 100, "source": "..."}].

    Sem histórico, devolve a premissa de 100 com a origem "premissa".
    """
    rows = sorted(lot_history or [], key=lambda r: r["since"])
    chosen = None
    for r in rows:
        if on is None or date.fromisoformat(str(r["since"])) <= on:
            chosen = r
    if chosen is None:
        return DEFAULT_LOT, "premissa"
    size = int(chosen["size"])
    if size < 1:
        raise LedgerError("lote padrão inválido")
    return size, chosen.get("source") or "informado"


def to_shares(quantity: int, unit: str, lot: int) -> int:
    """Converte a quantidade digitada em ações. unit: 'acoes' ou 'lotes'."""
    if not isinstance(quantity, int) or quantity <= 0:
        raise LedgerError("quantidade deve ser inteira e positiva")
    if unit == "lotes":
        return quantity * lot
    if unit == "acoes":
        return quantity
    raise LedgerError("unidade desconhecida")


def decompose(shares: int, lot: int) -> dict:
    """135 ações com lote 100 -> 1 lote completo + 35 ações."""
    return {"lotes": shares // lot, "restante": shares % lot, "lote": lot}


def validate_market(shares: int, lot: int, market: str) -> None:
    """Mercado padrão: múltiplo inteiro do lote. Fracionário: 1 até lote-1."""
    if shares <= 0:
        raise LedgerError("quantidade deve ser inteira e positiva")
    if market == "padrao":
        if shares % lot:
            raise LedgerError(f"no mercado padrão a quantidade deve ser múltiplo do lote ({lot})")
    elif market == "fracionario":
        if lot <= 1:
            raise LedgerError("este instrumento não tem mercado fracionário (lote 1)")
        if not 1 <= shares <= lot - 1:
            raise LedgerError(f"no mercado fracionário a quantidade vai de 1 a {lot - 1}")
    else:
        raise LedgerError("mercado desconhecido")


def base_ticker(ticker: str, known_bases: set[str] | None = None) -> str:
    """ABCD3F -> ABCD3, só se ABCD3 estiver no catálogo conhecido. Senão mantém."""
    t = (ticker or "").strip().upper().removesuffix(".SA")
    if t.endswith("F") and len(t) > 4 and known_bases and t[:-1] in known_bases:
        return t[:-1]
    return t


@precise
def lot_value(price, lot: int) -> Decimal:
    """Preço unitário × tamanho do lote (sem custos)."""
    return D(price) * lot


# ── estruturas do ledger ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class Trade:
    date: date
    side: str                 # "compra" | "venda"
    quantity: int             # em ações
    price: Decimal            # preço por ação
    costs: Decimal = ZERO     # custos diretamente atribuíveis
    market: str = "padrao"
    ticker: str = ""
    id: object = None
    seq: int = 0              # desempate entre operações do mesmo dia


@dataclass(frozen=True)
class CorporateEvent:
    id: str                   # identificador externo estável
    date: date                # data efetiva
    kind: str                 # "desdobramento" | "grupamento"
    new: int                  # novas ações
    old: int                  # ações antigas
    status: str = "confirmado"
    new_lot_size: int | None = None


@dataclass(frozen=True)
class FractionSettlement:
    event_id: str
    date: date
    amount: Decimal           # crédito efetivamente recebido


@dataclass
class FractionRight:
    event_id: str
    date: date
    shares: Decimal           # ex.: 0.5 ação
    cost: Decimal             # custo proporcional
    status: str = "pendente"  # "pendente" | "liquidado"
    amount: Decimal | None = None


@dataclass
class Position:
    quantity: int = 0
    cost: Decimal = ZERO
    realized: Decimal = ZERO
    fractions: list[FractionRight] = field(default_factory=list)
    steps: list[dict] = field(default_factory=list)
    applied_events: list[str] = field(default_factory=list)
    skipped_events: list[dict] = field(default_factory=list)

    @property
    def avg_price(self) -> Decimal | None:
        return self.cost / self.quantity if self.quantity else None

    @property
    def pending_fraction_cost(self) -> Decimal:
        return sum((f.cost for f in self.fractions if f.status == "pendente"), ZERO)


# ── motor ────────────────────────────────────────────────────────────────────

@precise
def replay(trades, events=(), settlements=(), as_of: date | None = None) -> Position:
    """Reconstrói a posição a partir do ledger, em ordem cronológica."""
    pos = Position()
    seen: set[str] = set()
    timeline = []
    for ev in events:
        if as_of and ev.date > as_of:
            continue
        timeline.append((ev.date, 0, 0, "evento", ev))
    for t in trades:
        if as_of and t.date > as_of:
            continue
        timeline.append((t.date, 1, t.seq, "operacao", t))
    for st in settlements:
        if as_of and st.date > as_of:
            continue
        timeline.append((st.date, 2, 0, "liquidacao", st))
    timeline.sort(key=lambda x: (x[0], x[1], x[2]))

    for _, _, _, kind, item in timeline:
        if kind == "evento":
            _apply_event(pos, item, seen)
        elif kind == "operacao":
            _apply_trade(pos, item)
        else:
            _apply_settlement(pos, item)
    return pos


def _apply_trade(pos: Position, t: Trade) -> None:
    qty, price, costs = t.quantity, D(t.price), D(t.costs)
    if not isinstance(qty, int) or qty <= 0:
        raise LedgerError("quantidade deve ser inteira e positiva")
    if price <= 0:
        raise LedgerError("preço deve ser positivo")
    if costs < 0:
        raise LedgerError("custos não podem ser negativos")

    if t.side == "compra":
        buy_cost = qty * price + costs
        pos.quantity += qty
        pos.cost += buy_cost
        pos.steps.append({"date": t.date, "tipo": "compra", "id": t.id, "quantidade": qty,
                          "custo": buy_cost, "qtd_final": pos.quantity, "pm": pos.avg_price})
    elif t.side == "venda":
        if qty > pos.quantity:
            raise LedgerError(f"venda de {qty} ações em {t.date.isoformat()} acima da posição disponível ({pos.quantity})")
        avg = pos.avg_price
        cost_out = qty * avg
        proceeds = qty * price - costs
        result = proceeds - cost_out
        pos.quantity -= qty
        pos.cost = ZERO if pos.quantity == 0 else pos.cost - cost_out
        pos.realized += result
        pos.steps.append({"date": t.date, "tipo": "venda", "id": t.id, "quantidade": qty,
                          "custo_baixado": cost_out, "receita_liquida": proceeds,
                          "resultado": result, "qtd_final": pos.quantity, "pm": pos.avg_price})
    else:
        raise LedgerError("tipo de operação desconhecido")


def _apply_event(pos: Position, ev: CorporateEvent, seen: set[str]) -> None:
    if ev.status != "confirmado":
        pos.skipped_events.append({"id": ev.id, "motivo": "não confirmado"})
        return
    if ev.id in seen:
        pos.skipped_events.append({"id": ev.id, "motivo": "duplicado"})
        return
    seen.add(ev.id)
    if ev.new <= 0 or ev.old <= 0:
        raise LedgerError("fator do evento inválido")
    if pos.quantity == 0:
        pos.skipped_events.append({"id": ev.id, "motivo": "sem posição na data"})
        return

    factor = D(ev.new) / D(ev.old)
    exact = pos.quantity * factor
    whole = int(exact.to_integral_value(rounding=ROUND_FLOOR))
    frac = exact - whole
    before = {"quantidade": pos.quantity, "custo": pos.cost, "pm": pos.avg_price}
    if frac:
        frac_cost = pos.cost * frac / exact
        pos.fractions.append(FractionRight(ev.id, ev.date, frac, frac_cost))
        pos.cost -= frac_cost
    pos.quantity = whole
    if whole == 0:
        pos.cost = ZERO
    pos.applied_events.append(ev.id)
    pos.steps.append({"date": ev.date, "tipo": ev.kind, "id": ev.id, "fator": f"{ev.new}:{ev.old}",
                      "antes": before, "qtd_final": pos.quantity, "pm": pos.avg_price,
                      "fracao": frac if frac else None})


def _apply_settlement(pos: Position, st: FractionSettlement) -> None:
    for f in pos.fractions:
        if f.event_id == st.event_id and f.status == "pendente":
            f.status = "liquidado"
            f.amount = D(st.amount)
            result = f.amount - f.cost
            pos.realized += result
            pos.steps.append({"date": st.date, "tipo": "liquidacao_fracao", "id": st.event_id,
                              "credito": f.amount, "custo_baixado": f.cost, "resultado": result})
            return
    raise LedgerError("não há fração pendente para este evento")


@precise
def eligible_income(trades, events, income_record_date: date, per_share, eligible_qty: int | None = None,
                    net_amount=None) -> dict:
    """Valor de um provento. Usa a quantidade informada ou a posição ao fim da data-com."""
    qty = eligible_qty if eligible_qty is not None else replay(trades, events, as_of=income_record_date).quantity
    gross = D(per_share) * qty
    return {"quantidade": qty, "bruto": gross, "liquido": D(net_amount) if net_amount is not None else None}


@precise
def market_snapshot(pos: Position, price) -> dict:
    """Valor de mercado e resultado não realizado com a cotação informada."""
    if price is None:
        return {"valor_mercado": None, "nao_realizado": None}
    mv = pos.quantity * D(price)
    return {"valor_mercado": mv, "nao_realizado": mv - pos.cost if pos.quantity else ZERO}


@precise
def split_preview(quantity: int, avg_price, new: int, old: int, lot: int) -> dict:
    """Antes/depois de um desdobramento/grupamento (para a tela). O lote não muda."""
    factor = D(new) / D(old)
    exact = quantity * factor
    whole = int(exact.to_integral_value(rounding=ROUND_FLOOR))
    cost = quantity * D(avg_price)
    frac = exact - whole
    frac_cost = cost * frac / exact if frac else ZERO
    return {
        "antes": {"quantidade": quantity, "pm": D(avg_price), "custo": cost, "valor_lote": D(avg_price) * lot},
        "depois": {"quantidade": whole, "pm": (cost - frac_cost) / whole if whole else None,
                   "custo": cost - frac_cost, "valor_lote": ((cost - frac_cost) / whole * lot) if whole else None},
        "fracao": {"acoes": frac, "custo": frac_cost} if frac else None,
        "lote": lot,
        "fator": factor,
        "obs": "O tamanho do lote é metadado do instrumento e não muda com o evento.",
    }
