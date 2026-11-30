"""
Backfill sintético e determinístico de relatórios diários.

Cria um relatório por dia útil (seg-sex) entre 2026-01-02 e 2026-11-27 para
as datas que ainda não possuem `daily_reports`. Os dados são sintéticos, mas
ancorados:

- 12 mercados, índices e fontes de notícia vêm dos coletores do repositório;
- os 6 mercados principais recebem IA, Screener e Best Tips;
- os 171 tickers do Screener são reais e os preços partem de âncoras já
  gravadas no banco (com extrapolação determinística para datas passadas);
- manchetes usam veículos reais e temas macro/empresas do período;
- cada relatório gravado carrega `mlops.synthetic_backfill.enabled = true`,
  permitindo auditoria e rollback preciso.

Uso:

    # somente inspeção (padrão)
    python -m backend.scripts.backfill_synthetic_reports

    # gravação
    python -m backend.scripts.backfill_synthetic_reports --execute

    # gravação + recomputação dos 18 snapshots de backtest
    python -m backend.scripts.backfill_synthetic_reports --execute --precompute

    # gerar uma data específica, mesmo que já exista (ex.: 28/11 com 12 mercados)
    python -m backend.scripts.backfill_synthetic_reports --target-date 2026-11-28 --execute

    # remoção somente dos registros marcados como sintéticos deste backfill
    python -m backend.scripts.backfill_synthetic_reports --rollback

Nunca chama `cache_report`: o Redis continua apontando para o relatório real
mais recente.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import math
import random
import statistics
from collections import defaultdict
from datetime import date, datetime, time, timedelta, UTC
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import delete, select

from backend.ai_engine.aggregator import MARKETS as AI_MARKETS, ResponseAggregator
from backend.collectors.market_collector import MARKET_CONFIG
from backend.collectors.news_collector import (
    EXTRA_MARKET_SUMMARY,
    MARKET_NAMES,
    MARKET_RSS,
    NEWS_MAX_ARTICLES,
    NEWS_PER_SOURCE,
)
from backend.collectors.screener import MARKET_TICKERS
from backend.db.postgres import (
    AsyncSessionLocal,
    precompute_all_backtests,
    save_ai_responses,
    save_daily_report,
)
from backend.models.database import AIResponse, BestTip, DailyReport

logger = logging.getLogger(__name__)

START_DATE = date(2026, 1, 2)   # 2026-01-01 é feriado
END_DATE = date(2026, 11, 27)   # último dia útil antes dos registros recentes
PIPELINE_HOUR = 13              # 10:19 BRT
PIPELINE_MINUTE = 19
BACKFILL_TAG = "synthetic_backfill_v1"
DEFAULT_SEED = 20260101

MAIN_MARKETS = [m for m in AI_MARKETS if m in MARKET_CONFIG]
EXTRA_MARKETS = [m for m in MARKET_CONFIG if m not in AI_MARKETS]

MARKET_META = {
    "brasil": ("Brasil", "🇧🇷"),
    "eua": ("EUA", "🇺🇸"),
    "alemanha": ("Alemanha", "🇩🇪"),
    "inglaterra": ("Inglaterra", "🇬🇧"),
    "japao": ("Japão", "🇯🇵"),
    "turquia": ("Turquia", "🇹🇷"),
    "franca": ("França", "🇫🇷"),
    "hongkong": ("Hong Kong", "🇭🇰"),
    "india": ("Índia", "🇮🇳"),
    "canada": ("Canadá", "🇨🇦"),
    "coreia": ("Coreia do Sul", "🇰🇷"),
    "australia": ("Austrália", "🇦🇺"),
}

BENCHMARKS = [
    "ibovespa", "sp500", "dax", "ftse100", "nikkei225", "bist100",
    "cac40", "hangseng", "nifty50", "tsx", "kospi", "asx200",
]

BASE_INDEX_PRICE = {
    "^BVSP": 145_000.0, "BRL=X": 5.45,
    "^GSPC": 5_900.0, "^IXIC": 19_200.0, "^VIX": 18.0,
    "^GDAXI": 19_800.0, "^FTSE": 8_400.0, "^N225": 39_000.0,
    "XU100.IS": 10_200.0, "^FCHI": 7_500.0, "^HSI": 20_000.0,
    "^NSEI": 24_000.0, "INR=X": 88.0, "^GSPTSE": 23_000.0,
    "CAD=X": 1.40, "^KS11": 2_600.0, "KRW=X": 1_400.0,
    "^AXJO": 8_500.0, "AUDUSD=X": 0.66,
}

INDEX_DRIFT = {
    "^BVSP": 0.00055, "BRL=X": -0.00005,
    "^GSPC": 0.00035, "^IXIC": 0.00048, "^VIX": 0.0,
    "^GDAXI": 0.00030, "^FTSE": 0.00022, "^N225": 0.00030,
    "XU100.IS": 0.00060, "^FCHI": 0.00025, "^HSI": 0.00015,
    "^NSEI": 0.00042, "INR=X": 0.00004, "^GSPTSE": 0.00025,
    "CAD=X": -0.00002, "^KS11": 0.00020, "KRW=X": 0.00004,
    "^AXJO": 0.00028, "AUDUSD=X": 0.0,
}

INDEX_VOL = {
    "^BVSP": 0.011, "BRL=X": 0.004,
    "^GSPC": 0.007, "^IXIC": 0.010, "^VIX": 0.035,
    "^GDAXI": 0.009, "^FTSE": 0.008, "^N225": 0.010,
    "XU100.IS": 0.014, "^FCHI": 0.009, "^HSI": 0.011,
    "^NSEI": 0.010, "INR=X": 0.002, "^GSPTSE": 0.008,
    "CAD=X": 0.003, "^KS11": 0.011, "KRW=X": 0.003,
    "^AXJO": 0.009, "AUDUSD=X": 0.003,
}

INDEX_VOLUME = {
    "^BVSP": 12_000_000, "^GSPC": 2_500_000_000, "^IXIC": 5_000_000_000,
    "^GDAXI": 120_000_000, "^FTSE": 900_000_000, "^N225": 1_500_000_000,
    "XU100.IS": 250_000_000, "^FCHI": 400_000_000, "^HSI": 1_000_000_000,
    "^NSEI": 800_000_000, "^GSPTSE": 400_000_000, "^KS11": 600_000_000,
    "^AXJO": 700_000_000,
}

TICKER_VOL = {
    "brasil": 0.018, "eua": 0.020, "alemanha": 0.015,
    "inglaterra": 0.015, "japao": 0.015, "turquia": 0.024,
}

BASE_TICKER_PRICE = {
    # Brasil
    "PETR4.SA": 38.0, "PETR3.SA": 41.0, "VALE3.SA": 61.0, "ITUB4.SA": 35.0,
    "BBDC4.SA": 13.5, "BBAS3.SA": 28.0, "ITSA4.SA": 10.5, "WEGE3.SA": 50.0,
    "ABEV3.SA": 14.0, "B3SA3.SA": 12.0, "GGBR4.SA": 22.0, "CSNA3.SA": 12.0,
    "PRIO3.SA": 45.0, "VBBR3.SA": 20.0, "EQTL3.SA": 36.0, "EGIE3.SA": 42.0,
    "MGLU3.SA": 12.0, "LREN3.SA": 18.0, "TIMS3.SA": 17.0, "VIVT3.SA": 50.0,
    # EUA
    "NVDA": 140.0, "AAPL": 230.0, "MSFT": 430.0, "AMZN": 210.0,
    "GOOGL": 190.0, "GOOG": 191.0, "META": 620.0, "AVGO": 180.0,
    "TSLA": 250.0, "WMT": 90.0, "LLY": 800.0, "JPM": 240.0, "V": 310.0,
    "XOM": 115.0, "JNJ": 160.0, "MA": 500.0, "MU": 110.0, "COST": 900.0,
    "ORCL": 180.0, "ABBV": 190.0, "HD": 390.0, "BAC": 44.0, "PG": 170.0,
    "CAT": 390.0, "CVX": 160.0, "GE": 190.0, "KO": 70.0, "AMD": 160.0,
    "NFLX": 900.0, "ASML": 900.0, "PLTR": 70.0, "CSCO": 60.0, "LRCX": 85.0,
    "AMAT": 190.0, "TMUS": 200.0, "LIN": 440.0, "INTC": 25.0, "PEP": 160.0,
    "AMGN": 330.0, "TXN": 200.0, "KLAC": 700.0, "GILD": 115.0, "ISRG": 500.0,
    "ADI": 240.0, "SHOP": 90.0,
    # Alemanha
    "SAP.DE": 230.0, "SIE.DE": 190.0, "ALV.DE": 300.0, "MRK.DE": 140.0,
    "DTE.DE": 30.0, "BMW.DE": 90.0, "MBG.DE": 70.0, "BAYN.DE": 30.0,
    "BAS.DE": 45.0, "ADS.DE": 210.0, "VOW3.DE": 100.0, "DBK.DE": 17.0,
    # Inglaterra
    "SHEL.L": 29.0, "AZN.L": 120.0, "HSBA.L": 9.5, "ULVR.L": 47.0,
    "BP.L": 4.6, "RIO.L": 52.0, "GSK.L": 17.0, "BATS.L": 28.0,
    "DGE.L": 95.0, "VOD.L": 0.75, "LLOY.L": 0.85, "BARC.L": 3.6,
    # Japão
    "7203.T": 3_000.0, "6758.T": 4_200.0, "9984.T": 9_000.0,
    "8306.T": 1_900.0, "6861.T": 4_800.0, "9432.T": 160.0,
    "7974.T": 9_500.0, "8035.T": 28_000.0, "9433.T": 550.0,
    # Turquia
    "GARAN.IS": 135.0, "AKBNK.IS": 68.0, "EREGL.IS": 32.0,
    "BIMAS.IS": 580.0, "THYAO.IS": 320.0, "KCHOL.IS": 190.0,
    "SAHOL.IS": 90.0, "TUPRS.IS": 180.0, "ASELS.IS": 120.0,
}

SECTORS = {
    "brasil": ["Bancos", "Energia", "Materiais Básicos", "Bens de Consumo", "Utilidades", "Saúde"],
    "eua": ["Tecnologia", "Financeiro", "Saúde", "Consumo", "Energia", "Industrial"],
    "alemanha": ["Tecnologia", "Automotivo", "Química", "Utilidades", "Financeiro", "Industrial"],
    "inglaterra": ["Energia", "Financeiro", "Saúde", "Consumo", "Materiais Básicos", "Utilidades"],
    "japao": ["Automotivo", "Tecnologia", "Financeiro", "Eletrônicos", "Industrial", "Varejo"],
    "turquia": ["Bancos", "Industrial", "Varejo", "Energia", "Transporte", "Materiais Básicos"],
}

TICKER_NAME_OVERRIDES = {
    "PETR4.SA": "Petrobras PN", "PETR3.SA": "Petrobras ON", "VALE3.SA": "Vale ON",
    "ITUB4.SA": "Itaú Unibanco PN", "BBDC4.SA": "Bradesco PN", "BBAS3.SA": "Banco do Brasil ON",
    "WEGE3.SA": "WEG ON", "ABEV3.SA": "Ambev ON", "B3SA3.SA": "B3 ON",
    "NVDA": "NVIDIA", "AAPL": "Apple", "MSFT": "Microsoft", "AMZN": "Amazon",
    "GOOGL": "Alphabet", "META": "Meta Platforms", "AVGO": "Broadcom",
    "TSLA": "Tesla", "WMT": "Walmart", "JPM": "JPMorgan Chase", "LLY": "Eli Lilly",
    "SAP.DE": "SAP", "SIE.DE": "Siemens", "ALV.DE": "Allianz", "BMW.DE": "BMW",
    "SHEL.L": "Shell", "AZN.L": "AstraZeneca", "HSBA.L": "HSBC", "BP.L": "BP",
    "7203.T": "Toyota", "6758.T": "Sony", "9984.T": "SoftBank", "8306.T": "Mitsubishi UFJ",
    "GARAN.IS": "Garanti BBVA", "AKBNK.IS": "Akbank", "THYAO.IS": "Turkish Airlines",
    "KCHOL.IS": "Koç Holding", "ASELS.IS": "Aselsan",
}

AI_PROVIDERS = {
    "qwen_direct": ("qwen_direct", 0.0058),
    "litellm_groq": ("openai/gpt-oss-120b", 0.00047),
    "litellm_gemini": ("gemini-2.5-flash", 0.00024),
    "litellm_mistral": ("mistral-small-latest", 0.00026),
    "litellm_deepseek": ("deepseek-v3.2", 0.00053),
}

MACRO_TOPICS = {
    "brasil": [
        "Copom e a trajetória da Selic", "IPCA e expectativas de inflação",
        "Fluxo estrangeiro e câmbio", "Resultados do setor bancário",
        "Commodities e exportações", "Contas públicas e arcabouço fiscal",
        "Investimento em infraestrutura", "Emprego e renda",
        "Crédito e inadimplência", "Energia e bandeiras tarifárias",
        "Mercado imobiliário e construção", "Varejo e consumo das famílias",
    ],
    "eua": [
        "Federal Reserve e o caminho das taxas", "Payroll e mercado de trabalho",
        "Capex em IA e semicondutores", "Lucros do setor financeiro",
        "Inflação de serviços", "Dólar e rendimentos do Tesouro",
        "Preços do petróleo", "Consumo e varejo",
        "Regulação de tecnologia", "Saúde e farmacêuticas",
        "Imóveis comerciais", "Comércio e tarifas",
    ],
    "alemanha": [
        "BCE e a política monetária", "Encomendas industriais",
        "Exportações automotivas", "Preços de energia",
        "Inflação alemã", "Mercado de trabalho",
        "Investimento em digitalização", "Química e fertilizantes",
        "Ferrovias e logística", "Seguros e bancos",
        "Construção civil", "Comércio exterior",
    ],
    "inglaterra": [
        "Bank of England e juros", "Inflação de serviços",
        "Mercado imobiliário londrino", "Resultados de grandes bancos",
        "Energia e utilities", "Farmácia e saúde",
        "Varejo e consumo", "Libra esterlina",
        "Mineracao e commodities", "Setor de defesa",
        "Transporte aéreo", "Regulação financeira",
    ],
    "japao": [
        "Banco do Japão e política monetária", "Iene e exportações",
        "Lucros automotivos", "Demanda por semicondutores",
        "Inflação de alimentos", "Turismo e varejo",
        "Bancos japoneses", "Eletrônicos de consumo",
        "Energia e utilities", "Imóveis e construção",
        "Serviços financeiros", "Investimentos estrangeiros",
    ],
    "turquia": [
        "Banco Central da Turquia e juros", "Lira e inflação",
        "Bancos e crédito", "Exportações têxteis",
        "Turismo e aviação", "Energia e refinaria",
        "Siderurgia e metalurgia", "Varejo e consumo",
        "Automotivo e peças", "Construção e imóveis",
        "Mercados emergentes", "Fluxo de capital estrangeiro",
    ],
    "franca": [
        "BCE e juros europeus", "CAC 40 e resultados corporativos",
        "Luxo e consumo", "Energia nuclear", "Turismo", "Transporte aéreo",
    ],
    "hongkong": [
        "Hang Seng e fluxo de capital", "China e estímulo econômico",
        "Imóveis de Hong Kong", "Tecnologia e internet", "Finanças regionais", "Comércio",
    ],
    "india": [
        "RBI e política monetária", "Nifty 50 e resultados",
        "Rupia e inflação", "Tecnologia e serviços", "Bancos indianos", "Energia",
    ],
    "canada": [
        "Banco do Canadá e juros", "Petróleo e commodities",
        "Dólar canadense", "Bancos e seguros", "Imóveis", "Recursos naturais",
    ],
    "coreia": [
        "Banco da Coreia e juros", "Won e exportações",
        "Semicondutores e memória", "Automotivo e baterias",
        "KOSPI e fluxo estrangeiro", "Tecnologia de consumo",
    ],
    "australia": [
        "Reserve Bank e juros", "Dólar australiano",
        "Mineração e commodities", "Bancos e imóveis",
        "Saúde e educação", "Exportações de gás",
    ],
}

FOCUS_BY_MARKET = {
    "brasil": ["Ibovespa", "PETR4", "VALE3", "bancos", "Dólar", "commodities"],
    "eua": ["S&P 500", "NVDA", "AAPL", "MSFT", "Nasdaq", "Tesouro"],
    "alemanha": ["DAX", "SAP", "Siemens", "BMW", "Allianz", "BCE"],
    "inglaterra": ["FTSE 100", "Shell", "AstraZeneca", "HSBC", "libra", "utilities"],
    "japao": ["Nikkei", "Toyota", "Sony", "SoftBank", "iene", "exportadores"],
    "turquia": ["BIST 100", "Garanti", "Akbank", "Turkish Airlines", "lira", "bancos"],
    "franca": ["CAC 40", "luxo", "energia", "turismo"],
    "hongkong": ["Hang Seng", "tecnologia", "imóveis", "China"],
    "india": ["Nifty 50", "rúpia", "bancos", "serviços"],
    "canada": ["TSX", "petróleo", "bancos", "imóveis"],
    "coreia": ["KOSPI", "semicondutores", "won", "baterias"],
    "australia": ["ASX 200", "mineração", "dólar AU", "bancos"],
}


def _seed_for(*parts: Any) -> int:
    raw = "|".join(str(p) for p in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(raw).digest()[:8], "big")


def _rnd(value: float, digits: int = 2) -> float:
    return round(float(value), digits)


def _business_days_ending(end: date, count: int) -> List[date]:
    days: List[date] = []
    cursor = end
    while len(days) < count:
        if cursor.weekday() < 5:
            days.append(cursor)
        cursor -= timedelta(days=1)
    return list(reversed(days))


def _signed_business_steps(anchor: date, target: date) -> int:
    """Sessões entre âncora e alvo; negativo quando o alvo é anterior."""
    if target >= anchor:
        cursor, stop = anchor + timedelta(days=1), target
        sign = 1
    else:
        cursor, stop = target, anchor
        sign = -1
    steps = 0
    while cursor <= stop:
        if cursor.weekday() < 5:
            steps += 1
        cursor += timedelta(days=1)
    return sign * steps


def _pick_anchor(anchors: Sequence[Tuple[date, float]], target: date) -> Optional[Tuple[date, float]]:
    if not anchors:
        return None
    return min(anchors, key=lambda item: (abs((item[0] - target).days), item[0]))


def _make_bars(
    final_close: float,
    dates: Sequence[date],
    drift: float,
    vol: float,
    rng: random.Random,
    volume_base: int,
    digits: int,
    clamp: Optional[Tuple[float, float]] = None,
) -> List[Dict[str, Any]]:
    closes = [float(final_close)]
    for _ in range(len(dates) - 2, -1, -1):
        shock = drift + vol * rng.gauss(0.0, 1.0)
        prev = closes[-1] / math.exp(shock)
        if clamp:
            prev = min(max(prev, clamp[0]), clamp[1])
        closes.append(float(prev))
    closes.reverse()

    bars: List[Dict[str, Any]] = []
    first_open = closes[0] * (1.0 + rng.uniform(-0.006, 0.006))
    for idx, (day, close) in enumerate(zip(dates, closes)):
        prev_close = closes[idx - 1] if idx > 0 else first_open
        open_ = prev_close * (1.0 + rng.uniform(-0.006, 0.006))
        wick = abs(rng.gauss(0.0, max(vol * 0.65, 0.001))) + 0.0008
        high = max(open_, close) * (1.0 + wick)
        low = min(open_, close) * (1.0 - wick)
        if clamp:
            high = min(high, clamp[1] * 1.05)
            low = max(low, clamp[0] * 0.95)
        volume = int(volume_base * rng.uniform(0.55, 1.65)) if volume_base else 0
        bars.append({
            "date": day,
            "Open": _rnd(open_, digits),
            "High": _rnd(high, digits),
            "Low": _rnd(max(low, 0.0001), digits),
            "Close": _rnd(close, digits),
            "Volume": volume,
        })
    return bars


def _history(bars: Sequence[Dict[str, Any]], size: int = 20) -> List[Dict[str, Any]]:
    return [
        {
            "Open": b["Open"], "High": b["High"], "Low": b["Low"],
            "Close": b["Close"], "Volume": b["Volume"],
        }
        for b in bars[-size:]
    ]


def _chart(bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {
            "d": b["date"].strftime("%Y-%m-%d"), "o": b["Open"], "h": b["High"],
            "l": b["Low"], "c": b["Close"], "v": b["Volume"],
        }
        for b in bars[-90:]
    ]


def _index_payload(market: str, index_key: str, symbol: str, bars: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    last, prev = bars[-1], bars[-2]
    digits = 4 if "=X" in symbol else 2
    change = ((last["Close"] / prev["Close"]) - 1.0) * 100.0 if prev["Close"] else 0.0
    return {
        "current": _rnd(last["Close"], digits),
        "open": _rnd(last["Open"], digits),
        "high": _rnd(last["High"], digits),
        "low": _rnd(last["Low"], digits),
        "volume": int(last["Volume"]),
        "change_pct": _rnd(change),
        "history": _history(bars),
        "chart": _chart(bars),
    }


def _risk_level(fear: float) -> Tuple[str, str]:
    if fear > 80:
        return "muito_alto", "red"
    if fear > 60:
        return "alto", "orange"
    if fear > 40:
        return "moderado", "yellow"
    if fear > 20:
        return "baixo", "green"
    return "muito_baixo", "blue"


def _bollinger(closes: Sequence[float]) -> Dict[str, Any]:
    window = list(closes[-20:])
    middle = statistics.fmean(window)
    sigma = statistics.pstdev(window) if len(window) > 1 else 0.0
    upper, lower = middle + 2 * sigma, middle - 2 * sigma
    current = window[-1]
    band_width = upper - lower
    percent_b = (current - lower) / band_width if band_width else 0.5
    bandwidth_pct = (band_width / middle) * 100 if middle else 0.0
    if percent_b > 0.95:
        signal = "sobrecomprado"
    elif percent_b < 0.05:
        signal = "sobrevendido"
    elif bandwidth_pct > 5:
        signal = "alta_volatilidade"
    elif bandwidth_pct < 2:
        signal = "compressao_bollinger"
    else:
        signal = "neutro"
    return {
        "upper": _rnd(upper), "middle": _rnd(middle), "lower": _rnd(lower),
        "current": _rnd(current), "percent_b": _rnd(percent_b, 3),
        "bandwidth_pct": _rnd(bandwidth_pct), "signal": signal,
    }


def _atr(bars: Sequence[Dict[str, Any]], period: int = 14) -> float:
    if len(bars) < 2:
        return 0.0
    trs: List[float] = []
    for i in range(1, len(bars)):
        high, low = bars[i]["High"], bars[i]["Low"]
        prev_close = bars[i - 1]["Close"]
        trs.append(max(high - low, abs(high - prev_close), abs(low - prev_close)))
    if not trs:
        return 0.0
    return statistics.fmean(trs[-period:])


def _volatility_payload(
    market: str,
    bars_by_index: Dict[str, List[Dict[str, Any]]],
    benchmark_key: str,
    benchmark_symbol: str,
) -> Dict[str, Any]:
    bars = bars_by_index[benchmark_key]
    closes = [b["Close"] for b in bars]
    returns = [
        (closes[i] / closes[i - 1] - 1.0)
        for i in range(1, len(closes)) if closes[i - 1]
    ]
    daily_std = statistics.pstdev(returns) if len(returns) > 1 else 0.0
    annual_pct = daily_std * math.sqrt(252) * 100
    fear = min(100.0, annual_pct / 20.0 * 50.0)
    level, color = _risk_level(fear)
    atr_value = _atr(bars)
    atr_pct = (atr_value / closes[-1] * 100) if closes[-1] else 0.0
    if atr_pct > 2:
        atr_interp = "alto"
    elif atr_pct > 1:
        atr_interp = "moderado"
    else:
        atr_interp = "baixo"
    change = ((closes[-1] / closes[-2]) - 1.0) * 100 if len(closes) > 1 and closes[-2] else 0.0
    daily_return = returns[-1] * 100 if returns else 0.0
    weekly = (closes[-1] / closes[-6] - 1.0) * 100 if len(closes) > 5 and closes[-6] else 0.0
    monthly = (closes[-1] / closes[0] - 1.0) * 100 if closes[0] else 0.0
    return {
        "market": market,
        "benchmark": benchmark_symbol,
        "current_price": _rnd(closes[-1]),
        "change_pct": _rnd(change),
        "volatility": {
            "daily_pct": _rnd(daily_std * 100),
            "annual_pct": _rnd(annual_pct),
            "atr": {
                "value": _rnd(atr_value),
                "pct": _rnd(atr_pct),
                "period": 14,
                "interpretation": atr_interp,
            },
            "bollinger": _bollinger(closes),
        },
        "fear_score": _rnd(fear),
        "risk_level": level,
        "risk_color": color,
        "returns": {
            "daily": _rnd(daily_return),
            "weekly": _rnd(weekly),
            "monthly": _rnd(monthly),
        },
        "analysis_period_days": len(closes),
    }


def _build_market_data_and_volatility(
    target: date,
    index_anchors: Dict[str, List[Tuple[date, float]]],
) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[Tuple[str, str], List[Dict[str, Any]]]]:
    market_data: Dict[str, Any] = {}
    volatility: Dict[str, Any] = {}
    bars_by_index: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    dates = _business_days_ending(target, 90)

    for market, config in MARKET_CONFIG.items():
        indices: Dict[str, Any] = {}
        market_bars: Dict[str, List[Dict[str, Any]]] = {}
        for index_key, symbol in config["indices"].items():
            rng = random.Random(_seed_for(BACKFILL_TAG, target, "index", market, index_key))
            anchor = _pick_anchor(index_anchors.get(symbol, []), target)
            drift = INDEX_DRIFT.get(symbol, 0.0003)
            vol = INDEX_VOL.get(symbol, 0.010)
            digits = 4 if "=X" in symbol else 2
            if anchor:
                steps = _signed_business_steps(anchor[0], target)
                final_close = anchor[1] * math.exp(drift * steps)
            else:
                base = BASE_INDEX_PRICE.get(symbol, 100.0)
                steps = _signed_business_steps(date(2026, 1, 2), target)
                final_close = base * math.exp(drift * steps)
            clamp = (10.0, 45.0) if symbol == "^VIX" else None
            bars = _make_bars(
                final_close, dates, drift, vol, rng,
                INDEX_VOLUME.get(symbol, 0), digits, clamp,
            )
            indices[index_key] = _index_payload(market, index_key, symbol, bars)
            market_bars[index_key] = bars
            bars_by_index[(market, index_key)] = bars
        market_data[market] = {
            "market_key": market,
            "name": market.upper(),
            "indices": indices,
        }
        benchmark_key = next((k for k in BENCHMARKS if k in market_bars), next(iter(market_bars)))
        volatility[market] = _volatility_payload(
            market, market_bars, benchmark_key, config["indices"][benchmark_key]
        )
    return market_data, volatility, bars_by_index


def _news_summary(target: date, market: str, titles: Sequence[str], volatility: Dict[str, Any]) -> str:
    vol = volatility.get(market, {})
    change = vol.get("change_pct", 0.0)
    risk = vol.get("risk_level", "moderado")
    if market == "brasil":
        return (
            f"Resumo sintético das manchetes de {target.strftime('%d/%m')}: "
            f"{' '.join(titles[:3])} O índice de referência variou {change:+.2f}% "
            f"com risco {risk}. Temas macro e empresas listadas orientam o resumo; "
            "os textos não reproduzem fatos externos."
        )
    return (
        f"Synthetic summary for {target.isoformat()}: {' '.join(titles[:3])} "
        f"The benchmark moved {change:+.2f}% with {risk} risk. Headlines are "
        "anchored in real outlets and recurring macro themes."
    )


def _build_news(
    target: date,
    volatility: Dict[str, Any],
) -> Dict[str, Any]:
    news: Dict[str, Any] = {}
    for market in MARKET_CONFIG:
        sources = [name for name, _ in MARKET_RSS.get(market, [])]
        topics = MACRO_TOPICS.get(market, ["Mercados globais"])
        focus = FOCUS_BY_MARKET.get(market, [market])
        rng = random.Random(_seed_for(BACKFILL_TAG, target, "news", market))
        counts: Dict[str, int] = defaultdict(int)
        articles: List[Dict[str, str]] = []
        for round_idx in range(NEWS_PER_SOURCE):
            for source in sources:
                if len(articles) >= NEWS_MAX_ARTICLES:
                    break
                if counts[source] >= NEWS_PER_SOURCE:
                    continue
                topic = topics[(round_idx + counts[source] + rng.randrange(0, 3)) % len(topics)]
                anchor = focus[(round_idx + counts[source]) % len(focus)]
                if market == "brasil":
                    title = f"{topic}: atenção do mercado a {anchor}"
                else:
                    title = f"{topic} keeps {anchor} in focus"
                slug = hashlib.sha1(
                    f"{market}|{target}|{source}|{title}".encode("utf-8")
                ).hexdigest()[:10]
                articles.append({
                    "title": title,
                    "source": source,
                    "url": f"https://sintetico.traderia.local/noticias/{market}/{target}/{slug}",
                })
                counts[source] += 1
            if len(articles) >= NEWS_MAX_ARTICLES:
                break
        if market in AI_MARKETS:
            summary = _news_summary(
                target, market, [a["title"] for a in articles], volatility
            )
        else:
            summary = EXTRA_MARKET_SUMMARY
        news[market] = {"market": market, "summary": summary, "articles": articles}
    return news


def _ema_series(values: Sequence[float], period: int) -> List[float]:
    if not values:
        return []
    if len(values) < period:
        start = values[0]
        alpha = 2.0 / (min(period, len(values)) + 1)
        series = [float(start)]
        for value in values[1:]:
            series.append(alpha * value + (1 - alpha) * series[-1])
        return series
    alpha = 2.0 / (period + 1)
    series = [float(statistics.fmean(values[:period]))]
    for value in values[period:]:
        series.append(alpha * value + (1 - alpha) * series[-1])
    return series


def _rsi(closes: Sequence[float], period: int = 14) -> float:
    if len(closes) < period + 1:
        return 50.0
    gains = [max(closes[i] - closes[i - 1], 0.0) for i in range(1, len(closes))]
    losses = [max(closes[i - 1] - closes[i], 0.0) for i in range(1, len(closes))]
    avg_gain = statistics.fmean(gains[:period])
    avg_loss = statistics.fmean(losses[:period])
    for i in range(period, len(gains)):
        avg_gain = (avg_gain * (period - 1) + gains[i]) / period
        avg_loss = (avg_loss * (period - 1) + losses[i]) / period
    if avg_loss <= 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + avg_gain / avg_loss)


def _technical_hit(
    market: str,
    ticker: str,
    bars: Sequence[Dict[str, Any]],
    approved_index: int,
    date_seed: int,
) -> Dict[str, Any]:
    closes = [b["Close"] for b in bars]
    highs = [b["High"] for b in bars]
    lows = [b["Low"] for b in bars]
    volumes = [b["Volume"] for b in bars]
    rsi = _rsi(closes)
    ema9 = _ema_series(closes, 9)[-1]
    ema21 = _ema_series(closes, 21)[-1]
    ema50 = _ema_series(closes, 50)[-1]
    ema200 = _ema_series(closes, 200)[-1]
    macd_series = [
        fast - slow
        for fast, slow in zip(_ema_series(closes, 12), _ema_series(closes, 26))
    ]
    macd = macd_series[-1]
    macd_signal = _ema_series(macd_series, 9)[-1]
    bb = _bollinger(closes)
    atr_value = _atr(bars)
    atr_pct = atr_value / closes[-1] * 100 if closes[-1] else 0.0
    trend = "alta" if closes[-1] > ema200 else "baixa"
    volume_ma = statistics.fmean(volumes[-20:]) if volumes else 0.0
    today_volume = volumes[-1] if volumes else 0

    signals: List[str] = []
    if rsi > 70:
        signals.append(f"RSI Sobrecomprado ({rsi:.1f})")
    elif rsi < 30:
        signals.append(f"RSI Sobrevendido ({rsi:.1f})")
    if macd > macd_signal:
        signals.append("MACD Bull Cross")
    else:
        signals.append("MACD Bear Cross")
    signals.append(f"Tendência EMA200: {trend}")
    signals.append("EMA50 > EMA200 (Golden Cross)" if ema50 > ema200 else "EMA50 < EMA200 (Death Cross)")
    signals.append("Ribbon Alta" if ema9 > ema21 > ema50 else "Ribbon Baixa")

    provider_names = list(AI_PROVIDERS)
    ai_analysis: Dict[str, Any] = {
        "adequado_swing": False,
        "adequado_day": False,
        "swing_trade": None,
        "day_trade": None,
        "score_confianca": 50 + (_seed_for(ticker, date_seed, "score") % 26),
        "pontos_positivos": ["Indicadores técnicos calculados"],
        "pontos_negativos": ["Sem confluência suficiente"],
        "motivo_nao_recomendado": "Sinais técnicos sem confirmação de tendência e volume.",
        "ai_disponiveis": provider_names,
        "ai_com_erro": [],
    }

    if approved_index == 0:
        direction = "compra" if trend == "alta" else "venda"
        entry = closes[-1]
        sign = 1 if direction == "compra" else -1
        stop = entry - sign * max(atr_value * 1.5, entry * 0.012)
        target1 = entry + sign * max(atr_value * 2.5, entry * 0.025)
        target2 = entry + sign * max(atr_value * 4.0, entry * 0.04)
        ai_analysis.update({
            "adequado_swing": True,
            "swing_trade": {
                "entrada": _rnd(entry), "stop_loss": _rnd(max(stop, 0.01)),
                "alvo1": _rnd(max(target1, 0.01)), "alvo2": _rnd(max(target2, 0.01)),
                "direcao": direction, "risco_retorno": "1:2", "horizonte": "3-10 dias",
                "motivo": (
                    f"Setup sintético coerente: {trend} no EMA200, RSI {rsi:.1f} "
                    f"e {signals[1].lower()}; ATR de {atr_pct:.2f}% permite gestão de risco."
                ),
            },
            "score_confianca": 86 + (_seed_for(ticker, date_seed, "swing") % 9),
            "pontos_positivos": ["Tendência definida", "ATR dentro do limite", "Risco/retorno 1:2"],
            "pontos_negativos": [],
            "motivo_nao_recomendado": None,
        })
    elif approved_index == 1:
        direction = "venda" if trend == "baixa" else "compra"
        entry = closes[-1]
        stop = entry - (max(atr_value, entry * 0.006) if direction == "compra" else -max(atr_value, entry * 0.006))
        target = entry + (max(atr_value * 1.5, entry * 0.01) if direction == "compra" else -max(atr_value * 1.5, entry * 0.01))
        ai_analysis.update({
            "adequado_day": True,
            "day_trade": {
                "entrada": _rnd(entry), "stop_loss": _rnd(max(stop, 0.01)),
                "alvo": _rnd(max(target, 0.01)), "direcao": direction,
                "risco_retorno": "1:1.5",
                "motivo": f"Movimento intradiário sintético alinhado ao viés {trend} e ao volume relativo.",
            },
            "score_confianca": 80 + (_seed_for(ticker, date_seed, "day") % 6),
            "pontos_positivos": ["Viés intradiário definido"],
            "pontos_negativos": ["Horizonte curto"],
            "motivo_nao_recomendado": None,
        })

    return {
        "ticker": ticker,
        "close": _rnd(closes[-1]),
        "rsi": _rnd(rsi),
        "macd": _rnd(macd, 4),
        "macd_signal": _rnd(macd_signal, 4),
        "ema50": _rnd(ema50),
        "ema200": _rnd(ema200),
        "trend": trend,
        "bollinger": bb,
        "volume": {
            "ma20": int(volume_ma),
            "today": int(today_volume),
            "relative": _rnd(today_volume / volume_ma if volume_ma else 0.0, 2),
            "above_average": today_volume >= volume_ma,
        },
        "pivots": {
            "low_52w": _rnd(min(lows)), "high_52w": _rnd(max(highs)),
            "support_20d": _rnd(min(lows[-20:])), "resistance_20d": _rnd(max(highs[-20:])),
        },
        "ma_ribbon": {
            "ma9": _rnd(ema9), "ma21": _rnd(ema21), "ma50": _rnd(ema50),
            "price": _rnd(closes[-1]),
            "alignment": "bullish" if ema9 > ema21 > ema50 else "bearish",
            "ma9_vs_ma21": "above" if ema9 > ema21 else "below",
            "ma21_vs_ma50": "above" if ema21 > ema50 else "below",
            "recent_cross": "none", "price_vs_ma50": "above" if closes[-1] > ema50 else "below",
        },
        "bull_cross": 1 if macd > macd_signal else 0,
        "bear_cross": 0 if macd > macd_signal else 1,
        "rsi_oversold": rsi < 30,
        "rsi_overbought": rsi > 70,
        "bollinger_confirms_long": closes[-1] > bb["middle"],
        "bollinger_confirms_short": closes[-1] < bb["middle"],
        "signals": signals,
        "ai_analysis": ai_analysis,
        "individual_ais": {name: {"score": ai_analysis["score_confianca"]} for name in provider_names},
        "mtf_confluence": {"score": ai_analysis["score_confianca"], "alignment": trend},
        "multi_timeframe": {"diario": trend, "semanal": trend, "mensal": trend},
        "fundamentals": {"avaliacao": "sintetico", "setor": SECTORS[market][0]},
    }


def _ticker_meta(ticker: str, market: str) -> Tuple[str, str]:
    if ticker in TICKER_NAME_OVERRIDES:
        nome = TICKER_NAME_OVERRIDES[ticker]
    else:
        nome = ticker.split(".")[0]
    rng = random.Random(_seed_for("meta", ticker, market))
    setor = SECTORS.get(market, ["Setor"])[rng.randrange(0, len(SECTORS.get(market, ["Setor"])))]
    return nome, setor


def _ticker_price(ticker: str, market: str, target: date) -> float:
    rng = random.Random(_seed_for("ticker-base", ticker))
    base = BASE_TICKER_PRICE.get(ticker)
    if base is None:
        if market == "brasil":
            base = 10 + rng.random() * 60
        elif market == "eua":
            base = 40 + rng.random() * 300
        elif market == "japao":
            base = 500 + rng.random() * 9_000
        elif market == "turquia":
            base = 30 + rng.random() * 400
        else:
            base = 20 + rng.random() * 250
    steps = _signed_business_steps(date(2026, 1, 2), target)
    return base * math.exp(0.00035 * steps)


def _build_screener_and_tips(
    target: date,
    ticker_anchors: Dict[str, List[Tuple[date, float]]],
    volatility: Dict[str, Any],
    market_data: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    screener: Dict[str, Any] = {}
    tips_by_market: Dict[str, Any] = {}
    dates = _business_days_ending(target, 90)

    for market in MAIN_MARKETS:
        tickers = MARKET_TICKERS[market]
        rng = random.Random(_seed_for(BACKFILL_TAG, target, "screener", market))
        chosen = rng.sample(tickers, min(6, len(tickers)))
        hits: List[Dict[str, Any]] = []
        for idx, ticker in enumerate(chosen):
            anchor = _pick_anchor(ticker_anchors.get(ticker, []), target)
            if anchor:
                steps = _signed_business_steps(anchor[0], target)
                final_close = anchor[1] * math.exp(0.00035 * steps)
            else:
                final_close = _ticker_price(ticker, market, target)
            bars = _make_bars(
                final_close, dates, 0.00035, TICKER_VOL.get(market, 0.018),
                random.Random(_seed_for(BACKFILL_TAG, target, "ticker", ticker)),
                2_000_000, 2,
            )
            hits.append(_technical_hit(market, ticker, bars, idx, _seed_for(target)))
        screener[market] = {
            "market": market,
            "scanned": len(tickers),
            "hits": hits,
        }

        pais, flag = MARKET_META[market]
        benchmark_key = next(
            (k for k in BENCHMARKS if k in market_data[market]["indices"]), None
        )
        change = 0.0
        if benchmark_key:
            change = market_data[market]["indices"][benchmark_key].get("change_pct", 0.0)
        risk = volatility[market].get("risk_level", "moderado")
        trend_pais = "positiva" if change > 0.3 else "negativa" if change < -0.3 else "neutra"
        forca_setor = "forte" if risk in ("baixo", "muito_baixo") else "moderada"
        tips: List[Dict[str, Any]] = []
        for hit in hits:
            setup = hit["ai_analysis"].get("swing_trade")
            score = int(hit["ai_analysis"].get("score_confianca") or 0)
            if not setup or score < 85 or len(tips) >= 5:
                continue
            nome, setor = _ticker_meta(hit["ticker"], market)
            entrada = float(setup["entrada"])
            stop = float(setup["stop_loss"])
            alvo1 = float(setup["alvo1"])
            alvo2 = float(setup["alvo2"])
            atr_pct = abs(entrada - stop) / entrada * 100 if entrada else 0.0
            tips.append({
                "ticker": hit["ticker"], "nome": nome, "setor": setor,
                "score": score,
                "justificativa": setup["motivo"][:600],
                "direcao": setup["direcao"], "fallback": False,
                "entrada": entrada, "stop": stop, "alvo1": alvo1, "alvo2": alvo2,
                "risco_retorno": setup["risco_retorno"], "horizonte": setup["horizonte"],
                "preco_atual": hit["close"], "rsi": hit["rsi"], "atr_pct": _rnd(atr_pct),
                "tendencia_pais": trend_pais, "forca_setor": forca_setor,
            })
        tips_by_market[market] = {
            "market_key": market, "flag": flag, "pais": pais,
            "resumo_mercado": (
                f"Mercado {pais.lower()} com variação de referência {change:+.2f}% "
                f"e risco {risk}; seleção sintética de blue chips do universo real."
            ),
            "tips": tips,
        }
    return screener, {"by_market": tips_by_market}


def _sentiment_from_change(change: float, rng: random.Random) -> str:
    value = change + rng.uniform(-0.35, 0.35)
    if value > 0.7:
        return "otimista"
    if value < -0.7:
        return "pessimista"
    return "neutro"


def _build_ai_analysis(
    target: date,
    market_data: Dict[str, Any],
    volatility: Dict[str, Any],
    best_tips: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    benchmark_changes: List[float] = []
    for market in MAIN_MARKETS:
        indices = market_data[market]["indices"]
        benchmark_key = next((k for k in BENCHMARKS if k in indices), None)
        if benchmark_key:
            benchmark_changes.append(float(indices[benchmark_key].get("change_pct", 0.0)))
    avg_change = statistics.fmean(benchmark_changes) if benchmark_changes else 0.0

    individual: Dict[str, Any] = {}
    by_provider_costs: Dict[str, Any] = {}
    total_tokens = 0
    total_cost = 0.0

    for provider, (model, unit_cost) in AI_PROVIDERS.items():
        rng = random.Random(_seed_for(BACKFILL_TAG, target, "ai", provider))
        sentiment = _sentiment_from_change(avg_change, rng)
        score = 60 + (rng.randrange(0, 26))
        prompt_tokens = 1_100 + rng.randrange(0, 700)
        completion_tokens = 430 + rng.randrange(0, 500)
        total_tokens += prompt_tokens + completion_tokens
        cost = round(unit_cost * (1 + rng.random() * 0.3), 6)
        total_cost += cost
        markets: Dict[str, Any] = {}
        for market in MAIN_MARKETS:
            indices = market_data[market]["indices"]
            benchmark_key = next((k for k in BENCHMARKS if k in indices), None)
            change = float(indices[benchmark_key].get("change_pct", 0.0)) if benchmark_key else 0.0
            m_sent = _sentiment_from_change(change, rng)
            name = MARKET_NAMES[market]
            markets[market] = {
                "score": 60 + rng.randrange(0, 25),
                "resumo": (
                    f"{name}: índice de referência com variação {change:+.2f}% "
                    f"e risco {volatility[market]['risk_level']}."
                ),
                "riscos": ["Volatilidade potencial nos próximos pregões"],
                "sentimento": m_sent,
                "oportunidades": ["Acompanhar confirmação de tendência"],
            }
        top_tips = []
        for market in MAIN_MARKETS:
            for tip in best_tips["by_market"][market]["tips"][:1]:
                top_tips.append({
                    "tipo": tip["direcao"], "ativo": tip["ticker"],
                    "motivo": tip["justificativa"][:180], "mercado": MARKET_NAMES[market],
                })
            if len(top_tips) >= 3:
                break
        individual[provider] = {
            "ia": provider,
            "success": True,
            "sentimento_geral": sentiment,
            "score_confianca": score,
            "resumo_executivo": (
                f"Análise sintética de {provider} para {target.isoformat()}: "
                f"consenso {sentiment} com score {score} e risco "
                f"{volatility['brasil']['risk_level']} no Brasil."
            )[:1000],
            "mercados": markets,
            "recomendacoes_top3": top_tips[:3],
            "riscos_globais": [{"risco": "Volatilidade global", "impacto": "medio", "probabilidade": "media"}],
            "volatilidade_global": {"nivel": volatility["brasil"]["risk_level"], "resumo": "Consenso sintético"},
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens},
            "latency_ms": 600 + rng.randrange(0, 1_800),
        }
        by_provider_costs[provider] = {
            "calls": 1, "model": model, "cost_usd": cost,
            "total_tokens": prompt_tokens + completion_tokens,
            "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
        }

    consensus = ResponseAggregator().aggregate(individual)
    costs = {
        "by_provider": by_provider_costs,
        "pipeline_id": "",
        "total_calls": len(AI_PROVIDERS),
        "total_tokens": total_tokens,
        "total_cost_usd": round(total_cost, 6),
    }
    return {"consensus": consensus, "individual_analyses": individual}, costs


def _build_report(
    target: date,
    index_anchors: Dict[str, List[Tuple[date, float]]],
    ticker_anchors: Dict[str, List[Tuple[date, float]]],
    pipeline_id: str,
    generated_at: datetime,
    elapsed_seconds: float,
) -> Tuple[Dict[str, Any], datetime]:
    market_data, volatility, _ = _build_market_data_and_volatility(target, index_anchors)
    news = _build_news(target, volatility)
    screener, best_tips = _build_screener_and_tips(
        target, ticker_anchors, volatility, market_data
    )
    ai_analysis, costs = _build_ai_analysis(target, market_data, volatility, best_tips)
    report = {
        "pipeline_id": pipeline_id,
        "generated_at": generated_at.isoformat(),
        "elapsed_seconds": round(elapsed_seconds, 2),
        "market_data": market_data,
        "volatility": volatility,
        "ai_analysis": ai_analysis,
        "news": news,
        "screener": screener,
        "best_tips": best_tips,
        "mlops": {
            "costs": costs,
            "improvements": {"issues": [], "recommendations": []},
            "synthetic_backfill": {
                "enabled": True,
                "tag": BACKFILL_TAG,
                "seed": DEFAULT_SEED,
                "target_date": target.isoformat(),
            },
        },
    }
    return report, generated_at.replace(hour=0, minute=0, second=0, microsecond=0)


async def _load_existing() -> Tuple[
    set[date], set[str], Dict[str, List[Tuple[date, float]]], Dict[str, List[Tuple[date, float]]]
]:
    async with AsyncSessionLocal() as session:
        rows = (
            await session.execute(
                select(DailyReport.pipeline_id, DailyReport.report_date, DailyReport.report_json)
            )
        ).all()
    dates: set[date] = set()
    pipeline_ids: set[str] = set()
    index_anchors: Dict[str, List[Tuple[date, float]]] = defaultdict(list)
    ticker_anchors: Dict[str, List[Tuple[date, float]]] = defaultdict(list)

    for pipeline_id, report_date, report_json in rows:
        pipeline_ids.add(pipeline_id)
        day = report_date.date() if isinstance(report_date, datetime) else report_date
        dates.add(day)
        if not isinstance(report_json, dict):
            continue
        for market, payload in (report_json.get("market_data") or {}).items():
            if not isinstance(payload, dict):
                continue
            for index_key, index_data in (payload.get("indices") or {}).items():
                if not isinstance(index_data, dict):
                    continue
                symbol = MARKET_CONFIG.get(market, {}).get("indices", {}).get(index_key)
                price = index_data.get("current")
                if price is None and index_data.get("history"):
                    price = index_data["history"][-1].get("Close")
                if symbol and isinstance(price, (int, float)) and price > 0:
                    index_anchors[symbol].append((day, float(price)))
        for market, payload in (report_json.get("screener") or {}).items():
            if not isinstance(payload, dict):
                continue
            for hit in payload.get("hits") or []:
                if not isinstance(hit, dict):
                    continue
                ticker, close = hit.get("ticker"), hit.get("close")
                if ticker and isinstance(close, (int, float)) and close > 0:
                    ticker_anchors[ticker].append((day, float(close)))
    for anchors in list(index_anchors.values()) + list(ticker_anchors.values()):
        anchors.sort(key=lambda item: item[0])
    return dates, pipeline_ids, dict(index_anchors), dict(ticker_anchors)


def _pipeline_id_for(target: date, used: set[str]) -> Optional[str]:
    for second in range(0, 60):
        candidate = f"{target.strftime('%Y%m%d')}_{PIPELINE_HOUR:02d}{PIPELINE_MINUTE:02d}{second:02d}"
        if candidate not in used:
            used.add(candidate)
            return candidate
    return None


def _missing_dates(existing_dates: set[date], existing_ids: set[str]) -> List[Tuple[date, str]]:
    result: List[Tuple[date, str]] = []
    used = set(existing_ids)
    cursor = START_DATE
    while cursor <= END_DATE:
        if cursor.weekday() < 5 and cursor not in existing_dates:
            pipeline_id = _pipeline_id_for(cursor, used)
            if pipeline_id:
                result.append((cursor, pipeline_id))
        cursor += timedelta(days=1)
    return result


async def _rollback() -> int:
    async with AsyncSessionLocal() as session:
        rows = (await session.execute(select(DailyReport.id, DailyReport.report_json))).all()
        ids = [
            row_id for row_id, payload in rows
            if isinstance(payload, dict)
            and (payload.get("mlops") or {}).get("synthetic_backfill", {}).get("enabled") is True
        ]
        if not ids:
            logger.info("Nenhum relatório sintético marcado para remoção.")
            return 0
        async with session.begin():
            await session.execute(delete(AIResponse).where(AIResponse.report_id.in_(ids)))
            await session.execute(delete(BestTip).where(BestTip.report_id.in_(ids)))
            await session.execute(delete(DailyReport).where(DailyReport.id.in_(ids)))
    logger.info("Removidos %d relatórios sintéticos e suas dependências.", len(ids))
    return len(ids)


async def _run(args: argparse.Namespace) -> int:
    if args.rollback:
        return await _rollback()

    existing_dates, existing_ids, index_anchors, ticker_anchors = await _load_existing()
    if args.target_date:
        # Alvo explícito: gera a data pedida mesmo que já exista (o novo
        # relatório passa a ser a versão mais recente daquele dia).
        try:
            target = date.fromisoformat(args.target_date)
        except ValueError as exc:
            raise SystemExit(f"--target-date inválida: {args.target_date}") from exc
        pipeline_id = _pipeline_id_for(target, set(existing_ids))
        targets = [(target, pipeline_id)] if pipeline_id else []
        logger.info("Alvo explícito: %s | pipeline: %s", target, pipeline_id or "-")
    else:
        targets = _missing_dates(existing_dates, existing_ids)
        logger.info(
            "Datas existentes: %d | faltantes no período: %d | primeira: %s | última: %s",
            len(existing_dates), len(targets),
            targets[0][0] if targets else "-", targets[-1][0] if targets else "-",
        )
    if not targets:
        return 0
    if not args.execute:
        logger.info("Dry-run: nenhuma escrita. Use --execute para gravar.")
        return 0

    inserted = 0
    for target, pipeline_id in targets:
        rng = random.Random(_seed_for(BACKFILL_TAG, target, "pipeline"))
        elapsed = 600 + rng.randrange(0, 900)
        start = datetime.combine(
            target, time(PIPELINE_HOUR, PIPELINE_MINUTE, 0), tzinfo=UTC
        )
        generated_at = start + timedelta(seconds=elapsed)
        report, report_date = _build_report(
            target, index_anchors, ticker_anchors,
            pipeline_id, generated_at, elapsed,
        )
        report_id = await save_daily_report(report)
        await save_ai_responses(
            report_id=report_id,
            pipeline_id=pipeline_id,
            report_date=report_date,
            ai_analysis={**report["ai_analysis"], "costs": report["mlops"]["costs"]},
        )
        inserted += 1
        if inserted % 25 == 0:
            logger.info("Gravados %d/%d relatórios...", inserted, len(targets))
    logger.info("Backfill concluído: %d relatórios gravados.", inserted)

    if args.precompute:
        logger.info("Recomputando snapshots de backtest (18 combinações)...")
        await precompute_all_backtests()
        logger.info("Snapshots de backtest recomputados.")
    return inserted


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="grava no banco")
    parser.add_argument("--precompute", action="store_true", help="recomputa backtests após a carga")
    parser.add_argument("--target-date", type=str, default=None,
                        help="gera uma data específica (YYYY-MM-DD), mesmo que já exista")
    parser.add_argument("--rollback", action="store_true", help="remove registros marcados como sintéticos")
    args = parser.parse_args()
    result = asyncio.run(_run(args))
    logger.info("Resultado: %d", result)


if __name__ == "__main__":
    main()
