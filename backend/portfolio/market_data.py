"""Séries de mercado com cache no banco (tabela pf_market_series).

Fontes:
- Banco Central, API SGS (pública, sem chave):
  https://api.bcb.gov.br/dados/serie/bcdata.sgs.{código}/dados?formato=json&dataInicial=dd/mm/aaaa&dataFinal=dd/mm/aaaa
    12  = Taxa DI / CDI, % ao dia, só dias úteis
    432 = Meta Selic, % ao ano
    195 = Poupança (depósitos a partir de 04/05/2012), rentabilidade % no período,
          por data-base (início do ciclo) com "dataFim" (aniversário)
  Consultas diárias limitadas a 10 anos por pedido: o código divide em blocos.
- Cotações B3: yfinance (o mesmo provedor do resto do projeto), com atraso e sem
  garantia de tempo real. Guardamos três séries por ticker:
    px:<TICKER>     fechamento NÃO ajustado (para posições registradas)
    pxadj:<TICKER>  fechamento ajustado só por desdobramentos (simulação, série de preço)
    tr:<TICKER>     fechamento ajustado por proventos (simulação, retorno total teórico)
  O não ajustado é reconstruído: Close (ajustado por splits) × produto dos fatores
  de desdobramento posteriores à data.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import and_, delete, func, select

from backend.models.portfolio import MarketSeriesPoint

log = logging.getLogger(__name__)

SGS_URL = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{code}/dados"
SGS = {"cdi": 12, "selic_meta": 432, "poupanca": 195}
REFRESH = timedelta(hours=6)
CHUNK_DAYS = 3600


class MarketDataError(RuntimeError):
    pass


def _br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def _parse_br(s: str) -> date:
    dd, mm, yy = s.split("/")
    return date(int(yy), int(mm), int(dd))


async def _fetch_sgs(code: int, start: date, end: date) -> list[tuple[date, Decimal, date | None]]:
    out = []
    async with httpx.AsyncClient(timeout=25) as client:
        cur = start
        while cur <= end:
            stop = min(end, cur + timedelta(days=CHUNK_DAYS))
            r = await client.get(SGS_URL.format(code=code),
                                 params={"formato": "json", "dataInicial": _br(cur), "dataFinal": _br(stop)})
            if r.status_code == 404:          # "Value(s) not found": período sem dados
                cur = stop + timedelta(days=1)
                continue
            r.raise_for_status()
            for row in r.json():
                out.append((_parse_br(row["data"]), Decimal(str(row["valor"])),
                            _parse_br(row["dataFim"]) if row.get("dataFim") else None))
            cur = stop + timedelta(days=1)
    return out


async def _cached(session, code: str, start: date, end: date):
    rows = (await session.execute(
        select(MarketSeriesPoint).where(and_(MarketSeriesPoint.code == code,
                                             MarketSeriesPoint.date >= start, MarketSeriesPoint.date <= end))
        .order_by(MarketSeriesPoint.date))).scalars().all()
    return rows


async def _meta(session, code: str):
    r = (await session.execute(select(func.min(MarketSeriesPoint.date), func.max(MarketSeriesPoint.date),
                                      func.max(MarketSeriesPoint.fetched_at))
                               .where(MarketSeriesPoint.code == code))).one()
    return r


async def _store(session, code: str, points, source: str, start: date | None = None, end: date | None = None):
    now = datetime.now(UTC)
    if start and end:
        await session.execute(delete(MarketSeriesPoint).where(and_(
            MarketSeriesPoint.code == code, MarketSeriesPoint.date >= start, MarketSeriesPoint.date <= end)))
    else:
        dates = [p[0] for p in points]
        if dates:
            await session.execute(delete(MarketSeriesPoint).where(and_(
                MarketSeriesPoint.code == code, MarketSeriesPoint.date.in_(dates))))
    for d, v, end_d in points:
        session.add(MarketSeriesPoint(code=code, date=d, value=v, end_date=end_d, source=source, fetched_at=now))
    await session.flush()


def _fresh(fetched_at) -> bool:
    if fetched_at is None:
        return False
    if fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=UTC)
    return datetime.now(UTC) - fetched_at < REFRESH


def _stale(hi: date, end: date, fetched_at) -> bool:
    """Precisa buscar de novo? Sim se o cache termina bem antes do fim pedido
    (mais que um fim de semana prolongado) ou se é antigo. Um cache recente que
    termina 1–4 dias antes é normal (fim de semana, dado do dia ainda não publicado)."""
    if end <= hi:
        return False
    return (end - hi).days > 4 or not _fresh(fetched_at)


async def bcb_series(session, name: str, start: date, end: date) -> dict:
    """{data: valor} da série oficial, com metadados de fonte e cobertura."""
    code = SGS[name]
    key = f"sgs:{code}"
    lo, hi, fetched = await _meta(session, key)
    error = None
    need = []
    if lo is None:
        need.append((start, end))
    else:
        if start < lo - timedelta(days=4):
            need.append((start, lo - timedelta(days=1)))
        if _stale(hi, end, fetched):
            need.append((hi + timedelta(days=1) if name != "poupanca" else hi - timedelta(days=40), end))
    for a, b in need:
        if a > b:
            continue
        try:
            pts = await _fetch_sgs(code, a, b)
            await _store(session, key, pts, f"Banco Central SGS {code}")
        except Exception as e:  # provedor fora: segue com o cache e avisa
            log.warning("SGS %s falhou: %s", code, e)
            error = f"Banco Central indisponível ({type(e).__name__}); usando dados em cache."
    rows = await _cached(session, key, start, end)
    data = {r.date: Decimal(r.value) for r in rows}
    return {
        "dados": data,
        "fonte": f"Banco Central do Brasil — SGS {code}",
        "unidade": {"cdi": "% ao dia", "selic_meta": "% ao ano", "poupanca": "% no ciclo (data-base)"}[name],
        "ultima_data": max(data) if data else None,
        "atualizado_em": max((r.fetched_at for r in rows), default=None),
        "erro": error,
    }


def _yf_history(symbol: str, start: date, end: date):
    import yfinance as yf
    t = yf.Ticker(symbol)
    h = t.history(start=start.isoformat(), end=(end + timedelta(days=1)).isoformat(),
                  interval="1d", auto_adjust=False, actions=True)
    return h


async def stock_series(session, ticker: str, start: date, end: date) -> dict:
    """Séries de preço do ticker base (ex.: PETR4 → PETR4.SA). ^BVSP para o Ibovespa."""
    symbol = ticker if ticker.startswith("^") else f"{ticker}.SA"
    lo, hi, fetched = await _meta(session, f"px:{ticker}")
    error = None
    if lo is None or start < lo - timedelta(days=7) or _stale(hi, end, fetched):
        a = min(start, lo) if lo else start
        try:
            h = await asyncio.get_running_loop().run_in_executor(None, _yf_history, symbol, a, end)
            if h is None or h.empty:
                raise MarketDataError(f"o provedor não tem cotações para {ticker}")
            splits = [(i.date(), float(x)) for i, x in h["Stock Splits"].items() if x and x > 0] if "Stock Splits" in h else []
            px, adj, tr = [], [], []
            for i, row in h.iterrows():
                dd = i.date()
                if row["Close"] != row["Close"]:   # NaN
                    continue
                later = 1.0
                for sd, ratio in splits:
                    if sd > dd:
                        later *= ratio
                close = Decimal(str(round(float(row["Close"]), 6)))
                px.append((dd, close * Decimal(str(later)), None))
                adj.append((dd, close, None))
                if "Adj Close" in row and row["Adj Close"] == row["Adj Close"]:
                    tr.append((dd, Decimal(str(round(float(row["Adj Close"]), 6))), None))
            src = f"yfinance ({symbol})"
            # rebusca o período inteiro: um desdobramento novo muda o ajuste do passado
            await _store(session, f"px:{ticker}", px, src, a, end)
            await _store(session, f"pxadj:{ticker}", adj, src, a, end)
            await _store(session, f"tr:{ticker}", tr, src, a, end)
            await _store(session, f"split:{ticker}", [(sd, Decimal(str(r)), None) for sd, r in splits], src, a, end)
            divs = [(i.date(), Decimal(str(round(float(x), 8))), None) for i, x in h["Dividends"].items() if x and x > 0] if "Dividends" in h else []
            await _store(session, f"div:{ticker}", divs, src, a, end)
        except Exception as e:
            log.warning("cotações %s falharam: %s", ticker, e)
            error = str(e) if isinstance(e, MarketDataError) else f"provedor de cotações indisponível ({type(e).__name__})"
    out = {}
    for kind in ("px", "pxadj", "tr"):
        rows = await _cached(session, f"{kind}:{ticker}", start, end)
        out[kind] = {r.date: Decimal(r.value) for r in rows}
    splits = await _cached(session, f"split:{ticker}", date(1990, 1, 1), end)
    divs = await _cached(session, f"div:{ticker}", start, end)
    last = max(out["px"]) if out["px"] else None
    return {
        **out,
        "splits": [{"data": r.date, "fator": Decimal(r.value)} for r in splits],
        "dividendos": [{"data": r.date, "valor": Decimal(r.value)} for r in divs],
        "fonte": f"yfinance ({symbol}) — fechamento diário, com atraso",
        "ultima_data": last,
        "erro": error,
    }


def instrument_info(ticker: str) -> dict:
    """Nome e setor pelo provedor (melhor esforço). Lote não vem do provedor: premissa 100."""
    import yfinance as yf
    info = {}
    try:
        info = yf.Ticker(f"{ticker}.SA").get_info() or {}
    except Exception as e:
        log.info("info %s indisponível: %s", ticker, e)
    return {"name": info.get("longName") or info.get("shortName"), "sector": info.get("sector"),
            "currency": info.get("currency") or "BRL"}
