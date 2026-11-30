"""
Screener técnico por mercado: MACD crossover + RSI extremos.
Hits recebem análise de IA (Groq) com dados fundamentalistas + notícias.
Roda uma vez ao dia no pipeline. Resultados salvos no relatório diário.
"""

import asyncio
import logging
import os
import json
from typing import Dict, Any, List

import yfinance as yf
import numpy as np

from backend.ai_engine.validation import validate_trade_consistency

logger = logging.getLogger(__name__)

# Tickers por mercado — listas completas
def _dedup(lst):
    seen = set()
    return [x for x in lst if not (x in seen or seen.add(x))]

MARKET_TICKERS = {
    "brasil": _dedup([
        "ITUB4.SA","BBDC4.SA","BBAS3.SA","ITSA4.SA","SANB11.SA","BRSR6.SA","BPAC11.SA","BMGB4.SA","ABCB4.SA",
        "PINE4.SA","BSLI3.SA","INBR32.SA","PETR4.SA","PETR3.SA","RECV3.SA","PRIO3.SA","UGPA3.SA","VBBR3.SA","CSAN3.SA",
        "VALE3.SA","CSNA3.SA","USIM5.SA","GGBR4.SA","GOAU4.SA","FESA4.SA","CMIN3.SA","CBAV3.SA","AXIA3.SA","CMIG4.SA",
        "CPFE3.SA","ENGI11.SA","EQTL3.SA","AURE3.SA","EGIE3.SA","ENEV3.SA","CPLE3.SA","LIGT3.SA","ISAE4.SA",
        "VIVT3.SA","TIMS3.SA","OIBR3.SA","MGLU3.SA","LREN3.SA","AMER3.SA","BHIA3.SA","AUAU3.SA","ALPA4.SA","TFCO4.SA",
    ]),
    "eua": _dedup([
        "NVDA","AAPL","MSFT","AMZN","GOOGL","GOOG","META","AVGO","TSLA","WMT","LLY","JPM","V","XOM","JNJ","MA",
        "MU","COST","ORCL","ABBV","HD","BAC","PG","CAT","CVX","GE","KO","AMD","NFLX","ASML","PLTR","CSCO",
        "LRCX","AMAT","TMUS","LIN","INTC","PEP","AMGN","TXN","KLAC","GILD","ISRG","ADI","SHOP",
    ]),
    "alemanha": [
        "SAP.DE","SIE.DE","ALV.DE","MRK.DE","DTE.DE","BMW.DE","MBG.DE","BAYN.DE","BAS.DE","ADS.DE",
        "VOW3.DE","DBK.DE","MUV2.DE","RWE.DE","EOAN.DE","HEI.DE","FRE.DE","ZAL.DE","CON.DE","MTX.DE",
    ],
    "inglaterra": [
        "SHEL.L","AZN.L","HSBA.L","ULVR.L","BP.L","RIO.L","GSK.L","BATS.L","DGE.L","VOD.L",
        "LSEG.L","REL.L","NG.L","LLOY.L","BARC.L","NWG.L","IMB.L","EXPN.L","WPP.L",
    ],
    "japao": [
        "7203.T","6758.T","9984.T","8306.T","6861.T","9432.T","7974.T","4063.T","6367.T","8035.T",
        "9433.T","6954.T","7267.T","8316.T","4502.T","6501.T","9022.T","8411.T","6902.T","4661.T",
    ],
    "turquia": [
        "GARAN.IS","AKBNK.IS","EREGL.IS","BIMAS.IS","THYAO.IS","KCHOL.IS","SAHOL.IS","TCELL.IS","TUPRS.IS",
        "YKBNK.IS","HALKB.IS","VAKBN.IS","TOASO.IS","FROTO.IS","ARCLK.IS","TRALT.IS","PETKM.IS","ASELS.IS","EKGYO.IS",
    ],
}

RSI_PERIOD     = 14
RSI_OVERSOLD   = 30
RSI_OVERBOUGHT = 70
EMA_FAST       = 50
EMA_SLOW       = 200
BOLLINGER_PERIOD = 20
VOLUME_MA_PERIOD = 20
MIN_HISTORY    = EMA_SLOW + 10  # ~210 candles para EMA200 confiável
MA_RIBBON_PERIODS = [9, 21, 50]


def _calc_rsi(closes: np.ndarray, period: int = RSI_PERIOD) -> float:
    if len(closes) < period + 1:
        return 50.0
    delta = np.diff(closes)
    gain  = np.where(delta > 0, delta, 0.0)
    loss  = np.where(delta < 0, -delta, 0.0)
    # Wilder EMA
    avg_gain = np.mean(gain[:period])
    avg_loss = np.mean(loss[:period])
    for i in range(period, len(gain)):
        avg_gain = (avg_gain * (period - 1) + gain[i]) / period
        avg_loss = (avg_loss * (period - 1) + loss[i]) / period
    if avg_loss == 0:
        return 100.0
    return round(100 - (100 / (1 + avg_gain / avg_loss)), 2)


def _calc_macd(closes: np.ndarray):
    """Returns (macd_now, signal_now, macd_prev, signal_prev)."""
    if len(closes) < 26:
        return None
    def ema(arr, span):
        k = 2 / (span + 1)
        result = [arr[0]]
        for v in arr[1:]:
            result.append(v * k + result[-1] * (1 - k))
        return np.array(result)
    ema12  = ema(closes, 12)
    ema26  = ema(closes, 26)
    macd   = ema12 - ema26
    signal = ema(macd, 9)
    return macd[-1], signal[-1], macd[-2], signal[-2]


def _calc_ema(closes: np.ndarray, span: int) -> float | None:
    """Calcula EMA com multiplicador de Wilder. Retorna o valor mais recente."""
    if len(closes) < span:
        return None
    k = 2 / (span + 1)
    result = closes[0]
    for v in closes[1:]:
        result = v * k + result * (1 - k)
    return round(float(result), 4)


def _calc_bollinger(closes: np.ndarray, period: int = BOLLINGER_PERIOD) -> Dict[str, Any]:
    """Retorna upper, middle, lower e posição (%B) do preço atual nas Bandas de Bollinger."""
    if len(closes) < period:
        return {}
    recent  = closes[-period:]
    ma      = float(np.mean(recent))
    std     = float(np.std(recent))
    upper   = ma + 2 * std
    lower   = ma - 2 * std
    current = float(closes[-1])
    bandwidth = round(((upper - lower) / ma) * 100, 2) if ma != 0 else 0.0
    percent_b = round((current - lower) / (upper - lower), 3) if (upper - lower) != 0 else 0.5

    if current > upper:
        signal = "acima_banda_superior"
    elif current < lower:
        signal = "abaixo_banda_inferior"
    elif bandwidth > 5:
        signal = "alta_volatilidade"
    elif bandwidth < 2:
        signal = "compressão"
    else:
        signal = "neutro"

    return {
        "upper":       round(upper, 4),
        "middle":      round(ma, 4),
        "lower":       round(lower, 4),
        "percent_b":   percent_b,
        "bandwidth_pct": bandwidth,
        "signal":      signal,
    }


def _calc_volume_info(volumes: np.ndarray, period: int = VOLUME_MA_PERIOD) -> Dict[str, Any]:
    """Calcula volume relativo: vol_hoje / média_N_períodos."""
    if len(volumes) < period + 1:
        return {}
    vol_today = float(volumes[-1])
    vol_ma    = float(np.mean(volumes[-period - 1:-1]))  # média excluindo hoje
    relative  = round(vol_today / vol_ma, 2) if vol_ma > 0 else 0.0
    return {
        "today":        int(vol_today),
        "ma20":         int(vol_ma),
        "relative":     relative,   # >1.0 = acima da média
        "above_average": relative >= 1.0,
    }


def _calc_pivots(closes: np.ndarray, highs: np.ndarray, lows: np.ndarray,
                 period: int = 20) -> Dict[str, float]:
    """Suportes e resistências simples via máxima/mínima dos últimos N candles."""
    if len(closes) < period:
        return {}
    recent_high = float(np.max(highs[-period:]))
    recent_low  = float(np.min(lows[-period:]))
    high_52w    = float(np.max(highs)) if len(highs) >= 50 else recent_high
    low_52w     = float(np.min(lows))  if len(lows)  >= 50 else recent_low
    return {
        "resistance_20d": round(recent_high, 4),
        "support_20d":    round(recent_low,  4),
        "high_52w":       round(high_52w, 4),
        "low_52w":        round(low_52w,  4),
    }


def _calc_ma_ribbon(closes: np.ndarray) -> Dict[str, Any]:
    """Calcula MA 9/21/50, alinhamento (ribbon) e crosses recentes."""
    if len(closes) < 50:
        return {}

    def ema(arr, span):
        k = 2 / (span + 1)
        r = [arr[0]]
        for v in arr[1:]:
            r.append(v * k + r[-1] * (1 - k))
        return np.array(r)

    ma9  = round(float(ema(closes, 9)[-1]), 4)
    ma21 = round(float(ema(closes, 21)[-1]), 4)
    ma50 = round(float(ema(closes, 50)[-1]), 4)
    price = round(float(closes[-1]), 4)

    if ma9 > ma21 > ma50:
        alignment = "bullish"
    elif ma9 < ma21 < ma50:
        alignment = "bearish"
    else:
        alignment = "mixed"

    def _cross(arr_a, arr_b):
        if len(arr_a) < 2 or len(arr_b) < 2:
            return "none"
        a_prev, b_prev = arr_a[-2], arr_b[-2]
        a_now,  b_now  = arr_a[-1], arr_b[-1]
        if a_prev <= b_prev and a_now > b_now:
            return "golden"
        if a_prev >= b_prev and a_now < b_now:
            return "death"
        return "none"

    ema9_arr  = ema(closes, 9)
    ema21_arr = ema(closes, 21)
    ema50_arr = ema(closes, 50)

    ma9_21_cross  = _cross(ema9_arr, ema21_arr)
    ma21_50_cross = _cross(ema21_arr, ema50_arr)

    if ma9_21_cross == "golden" and ma21_50_cross == "golden":
        recent_cross = "double_golden"
    elif ma9_21_cross == "death" and ma21_50_cross == "death":
        recent_cross = "double_death"
    elif ma9_21_cross != "none":
        recent_cross = ma9_21_cross
    elif ma21_50_cross != "none":
        recent_cross = ma21_50_cross
    else:
        recent_cross = "none"

    return {
        "ma9": ma9, "ma21": ma21, "ma50": ma50, "price": price,
        "alignment": alignment,
        "ma9_vs_ma21": "above" if ma9 > ma21 else "below",
        "ma21_vs_ma50": "above" if ma21 > ma50 else "below",
        "price_vs_ma50": "above" if price > ma50 else "below",
        "recent_cross": recent_cross,
    }


MTF_TIMEFRAMES = {
    "daily":   {"period": "1y",  "interval": "1d"},
    "weekly":  {"period": "5y",  "interval": "1wk"},
    "monthly": {"period": "max", "interval": "1mo"},
}


def _fetch_mtf_data(ticker: str) -> Dict[str, Any]:
    """Busca dados multi-timeframe (diário/semanal/mensal) e calcula MA ribbon para cada."""
    mtf = {}
    for tf_name, tf_cfg in MTF_TIMEFRAMES.items():
        try:
            hist = yf.Ticker(ticker).history(
                period=tf_cfg["period"], interval=tf_cfg["interval"], auto_adjust=True
            )
            if hist.empty or len(hist) < 50:
                mtf[tf_name] = {"error": "dados insuficientes"}
                continue
            closes = hist["Close"].dropna().values.astype(float)
            ribbon = _calc_ma_ribbon(closes)
            if not ribbon:
                mtf[tf_name] = {"error": "cálculo MA ribbon indisponível"}
                continue
            mtf[tf_name] = ribbon
        except Exception as e:
            mtf[tf_name] = {"error": str(e)[:100]}
    return mtf


def _assess_mtf_confluence(mtf_data: Dict[str, Any]) -> Dict[str, Any]:
    """Avalia confluência entre os 3 timeframes (diário/semanal/mensal)."""
    alignments = {}
    for tf in ("daily", "weekly", "monthly"):
        tf_data = mtf_data.get(tf, {})
        if "error" not in tf_data:
            alignments[tf] = tf_data.get("alignment", "mixed")
        else:
            alignments[tf] = "unavailable"

    available = {k: v for k, v in alignments.items() if v != "unavailable"}
    if not available:
        return {"score": 0, "alignment": "unavailable", "description": "Sem dados multi-timeframe"}

    dominant = max(set(available.values()), key=list(available.values()).count)
    if dominant in ("bullish", "bearish"):
        agree = sum(1 for v in available.values() if v == dominant)
    else:
        agree = 0
        dominant = "mixed"

    total = len(available)
    if agree == total and total == 3:
        strength = "forte"
    elif agree >= 2:
        strength = "moderada"
    elif agree >= 1:
        strength = "fraca"
    else:
        strength = "sem_confluencia"

    return {
        "score": agree,
        "total": total,
        "alignment": dominant,
        "strength": strength,
        "description": f"{agree}/{total} timeframes {dominant}",
        "per_timeframe": alignments,
    }


def _screen_ticker(ticker: str, keep_all: bool = False) -> Dict[str, Any] | None:
    """Indicadores técnicos de um ativo.

    keep_all=False: devolve só quem passa no filtro técnico (comportamento original).
    keep_all=True: devolve todos, com "filtro_tecnico" e "forca_tecnica" para ordenar.
    """
    import time
    # Retry wrapper for transient yfinance DNS failures (guce.yahoo.com)
    hist = None
    last_exc = None
    for attempt in range(3):
        try:
            hist = yf.Ticker(ticker).history(period="1y", interval="1d", auto_adjust=True)
            if hist.empty and attempt < 2:
                # Transient empty — yfinance logs "Could not resolve host" but returns empty
                logger.debug(f"Screener {ticker} empty (attempt {attempt+1}/3) — retrying")
                time.sleep(1 + attempt)
                continue
            break
        except Exception as e:
            last_exc = e
            is_transient = any(k in str(e).lower() for k in ("could not resolve", "name or service", "timeout", "temporarily", "connection", "curl"))
            if is_transient and attempt < 2:
                logger.debug(f"Screener {ticker} transient (attempt {attempt+1}): {e} — retrying")
                time.sleep(1 + attempt)
                continue
            logger.debug(f"Screener skip {ticker}: {e}")
            return None
    if last_exc and hist is None:
        logger.debug(f"Screener skip {ticker}: {last_exc}")
        return None
    try:
        if hist is None or hist.empty or len(hist) < 30:
            return None

        closes  = hist["Close"].dropna().values.astype(float)
        highs   = hist["High"].dropna().values.astype(float)
        lows    = hist["Low"].dropna().values.astype(float)
        volumes = hist["Volume"].dropna().values.astype(float)

        rsi    = _calc_rsi(closes)
        macd_r = _calc_macd(closes)
        if macd_r is None:
            return None
        macd_now, sig_now, macd_prev, sig_prev = macd_r

        # ── EMAs de tendência ───────────────────────────────────────────────
        ema50  = _calc_ema(closes, EMA_FAST)
        ema200 = _calc_ema(closes, EMA_SLOW) if len(closes) >= EMA_SLOW else None
        current_close = float(closes[-1])

        # Direção da tendência: acima/abaixo/transição
        if ema200 is not None:
            if current_close > ema200:
                trend = "alta"        # preço acima da EMA200
            elif current_close < ema200:
                trend = "baixa"       # preço abaixo da EMA200
            else:
                trend = "transição"
        else:
            trend = "indefinido"      # histórico insuficiente para EMA200

        # ── Sinais base ─────────────────────────────────────────────────────
        bull_cross = (macd_prev < sig_prev) and (macd_now >= sig_now)
        bear_cross = (macd_prev > sig_prev) and (macd_now <= sig_now)
        rsi_os     = rsi < RSI_OVERSOLD
        rsi_ob     = rsi > RSI_OVERBOUGHT

        # ── Filtro de tendência (EMA200) ────────────────────────────────────
        # LONG só passa se preço acima da EMA200 (ou EMA200 indisponível)
        # SHORT só passa se preço abaixo da EMA200 (ou EMA200 indisponível)
        if ema200 is not None:
            long_signals  = (bull_cross or rsi_os)  and trend == "alta"
            short_signals = (bear_cross or rsi_ob)  and trend == "baixa"
        else:
            long_signals  = bull_cross or rsi_os
            short_signals = bear_cross or rsi_ob

        passou_filtro = bool(long_signals or short_signals)
        if not passou_filtro and not keep_all:
            return None

        # ── Bollinger ───────────────────────────────────────────────────────
        bollinger = _calc_bollinger(closes)

        # Confirmação Bollinger para RSI extremos:
        # RSI sobrecomprado é mais confiável se preço também ultrapassou banda superior
        # RSI sobrevendido é mais confiável se preço também caiu abaixo da banda inferior
        bollinger_confirms_long  = bollinger.get("signal") == "abaixo_banda_inferior"
        bollinger_confirms_short = bollinger.get("signal") == "acima_banda_superior"

        # ── Volume ──────────────────────────────────────────────────────────
        volume_info = _calc_volume_info(volumes)

        # ── Suportes / Resistências ─────────────────────────────────────────
        pivots = _calc_pivots(closes, highs, lows)

        # ── MA Ribbon diário (9/21/50) ─────────────────────────────────────
        ma_ribbon = _calc_ma_ribbon(closes)

        # ── Monta sinais ────────────────────────────────────────────────────
        signals = []
        if bull_cross: signals.append("MACD Bull Cross")
        if bear_cross: signals.append("MACD Bear Cross")
        if rsi_os:     signals.append(f"RSI Sobrevendido ({rsi})")
        if rsi_ob:     signals.append(f"RSI Sobrecomprado ({rsi})")
        if bollinger_confirms_long:  signals.append("Bollinger: abaixo banda inferior")
        if bollinger_confirms_short: signals.append("Bollinger: acima banda superior")

        # Agrupamento de tendência EMA nos sinais
        if ema200 is not None:
            signals.append(f"Tendência EMA200: {trend} (preço={'acima' if trend == 'alta' else 'abaixo'})")
        if ema50 is not None and ema200 is not None:
            ema_cross = "EMA50 > EMA200 (Golden Cross)" if ema50 > ema200 else "EMA50 < EMA200 (Death Cross)"
            signals.append(ema_cross)

        if ma_ribbon:
            ribbon_label = {"bullish": "Ribbon Alta", "bearish": "Ribbon Baixa", "mixed": "Ribbon Entrelaçado"}.get(ma_ribbon["alignment"], "")
            if ribbon_label:
                signals.append(ribbon_label)
            cross = ma_ribbon.get("recent_cross", "none")
            if cross == "golden":
                signals.append("MA9 cruzou MA21 ↑")
            elif cross == "death":
                signals.append("MA9 cruzou MA21 ↓")
            elif cross == "double_golden":
                signals.append("Double Golden Cross (MA9↑MA21↑MA50)")
            elif cross == "double_death":
                signals.append("Double Death Cross (MA9↓MA21↓MA50)")

        # Força técnica (0-10): ordena os ativos para escolher os 5 da análise completa
        forca = ((2 if passou_filtro else 0)
                 + (3 if (bull_cross or bear_cross) else 0)
                 + (2 if (rsi_os or rsi_ob) else 0)
                 + (1 if (bollinger_confirms_long or bollinger_confirms_short) else 0)
                 + (1 if volume_info.get("above_average") else 0)
                 + (1 if ma_ribbon and ma_ribbon.get("alignment") in ("bullish", "bearish") else 0))

        return {
            "ticker":                ticker,
            "close":                 round(current_close, 2),
            "filtro_tecnico":        passou_filtro,
            "forca_tecnica":         forca,
            "rsi":                   rsi,
            "macd":                  round(float(macd_now), 4),
            "macd_signal":           round(float(sig_now), 4),
            "ema50":                 ema50,
            "ema200":                ema200,
            "trend":                 trend,
            "bollinger":             bollinger,
            "volume":                volume_info,
            "pivots":                pivots,
            "ma_ribbon":             ma_ribbon,
            "signals":               signals,
            "bull_cross":            int(bull_cross),
            "bear_cross":            int(bear_cross),
            "rsi_oversold":          int(rsi_os),
            "rsi_overbought":        int(rsi_ob),
            "bollinger_confirms_long":  int(bollinger_confirms_long),
            "bollinger_confirms_short": int(bollinger_confirms_short),
            "ai_analysis":           None,
        }
    except Exception as e:
        logger.debug(f"Screener skip {ticker}: {e}")
        return None


TRADE_PROMPT = """Você é um analista financeiro quantitativo sênior especializado em estratégias Long & Short. Sua análise deve ser puramente matemática, fria e técnica.

IMPORTANTE: Considere operações de VENDA (SHORT) com o MESMO PESO que operações de COMPRA (LONG).
Se os sinais técnicos indicarem queda (MACD Bear Cross, RSI elevado), recomende SHORT sem hesitação.

## Ativo: {ticker} | Preço atual: {close}
## Tipo de ativo: {asset_type}

### Sinais Técnicos Detectados:
{signals}

### Indicadores Quantitativos:
- RSI (14): {rsi}
- MACD: {macd} | Signal: {macd_signal}
- EMA 50: {ema50} | EMA 200: {ema200}
- Tendência EMA200: {trend} (preço {trend_detail})
- Bollinger: superior={bb_upper} | média={bb_middle} | inferior={bb_lower} | %B={bb_percent_b} | sinal={bb_signal}
- Volume hoje: {vol_today} | Média 20p: {vol_ma20} | Relativo: {vol_relative}x {vol_strength}

### Suportes e Resistências:
- Resistência 20 dias: {resist_20d} | Suporte 20 dias: {support_20d}
- Máxima 52 semanas: {high_52w} | Mínima 52 semanas: {low_52w}

### Multi-Timeframe Analysis (MA Ribbon 9/21/50):
{mtf_section}

### Dados Fundamentalistas:
{fundamentals}

### Notícias Recentes:
{news}

## Regras de Operação (Protocolo Hedge Fund):
1. COMPRA (LONG):
   - Alvos devem ser ACIMA da entrada. Stop Loss ABAIXO da entrada.
   - RECOMENDADO: MACD Bull Cross + RSI < 60 + preço ACIMA da EMA200.
   - REJEIÇÃO: RSI >= 70 — PROIBIDO comprar.
   - REJEIÇÃO: preço ABAIXO da EMA200 para operações de compra.
   - ZONA DE RISCO: RSI entre 60 e 69 — permitido apenas com R/R >= 1:3.
   - CONFIRMAÇÃO EXTRA: RSI sobrevendido + preço abaixo da Banda Inferior de Bollinger.

2. VENDA (SHORT):
   - Alvos devem ser ABAIXO da entrada. Stop Loss ACIMA da entrada.
   - RECOMENDADO: MACD Bear Cross + RSI > 40 + preço ABAIXO da EMA200.
   - REJEIÇÃO: RSI <= 30 — PROIBIDO vender.
   - REJEIÇÃO: preço ACIMA da EMA200 em tendência de alta clara para operações de short.
   - ZONA DE RISCO: RSI entre 31 e 39 — permitido apenas com R/R >= 1:3.
   - CONFIRMAÇÃO EXTRA: RSI sobrecomprado + preço acima da Banda Superior de Bollinger.

3. VOLUME:
   - Volume relativo >= 1.2x confirma o sinal técnico (dinheiro real por trás do movimento).
   - Volume relativo < 0.7x é sinal de fraqueza — reduz a confiança da operação.
   - MACD cross sem volume confirmatório (< 1.0x) tem maior chance de ser falso sinal.

4. SUPORTES E RESISTÊNCIAS:
   - Para LONG: alvos devem considerar a resistência de 20 dias e máxima 52 semanas.
   - Para SHORT: alvos devem considerar o suporte de 20 dias e mínima 52 semanas.
   - Não abra operação se o preço estiver pressionando suporte/resistência sem rompimento confirmado.

5. GESTÃO DE RISCO:
   - SÓ marque adequado_swing=true ou adequado_day=true se score_confianca >= 80 E houver confluência de pelo menos 2 indicadores.
   - Só marque adequado_swing=true se Risco/Retorno for no mínimo 1:2.
   - Só marque adequado_day=true se Risco/Retorno for no mínimo 1:1.5.
   - Use o ATR implícito (largura das Bollinger Bands / volatilidade) para dimensionar stop dinâmico.
   - Se a direção for venda (short), o motivo deve deixar claro o potencial de queda.

6. MULTI-TIMEFRAME (MA Ribbon 9/21/50):
   - O alinhamento MA9 > MA21 > MA50 = trend forte de alta (ribbon verde). Alinhamento MA9 < MA21 < MA50 = trend forte de baixa (ribbon vermelho).
   - Confluência "forte" (3/3 timeframes alinhados) é o MAIOR confirmador — BOOSTE a confiança em +10 pontos.
   - Confluência "fraca" ou "mixed" (1/3 ou nenhum alinhado) é RED FLAG — REDUZA confiança em -15 pontos e seja mais rigoroso com stops.
   - Golden Cross recente no semanal/mensal tem MUITO mais peso que no diário — valida entradas swing.
   - Inclua na justificativa: estado do ribbon em cada timeframe e confluência.

## Tarefa
Analise se há uma oportunidade assimétrica de trade agora considerando TODOS os indicadores acima.
Se o mercado estiver lateral, sem confluência de sinais, com volume fraco ou sem alinhamento com a EMA200, decline a operação.
Retorne APENAS JSON válido:

{{
  "adequado_swing": true/false,
  "adequado_day": true/false,
  "swing_trade": {{
    "direcao": "compra|venda",
    "entrada": 0.00,
    "stop_loss": 0.00,
    "alvo1": 0.00,
    "alvo2": 0.00,
    "risco_retorno": "1:X",
    "horizonte": "3-10 dias",
    "motivo": "justificativa técnica incluindo EMA200, volume e Bollinger"
  }},
  "day_trade": {{
    "direcao": "compra|venda",
    "entrada": 0.00,
    "stop_loss": 0.00,
    "alvo": 0.00,
    "risco_retorno": "1:X",
    "motivo": "justificativa técnica da operação"
  }},
  "pontos_positivos": ["..."],
  "pontos_negativos": ["..."],
  "motivo_nao_recomendado": "se ambos false, explique o porquê mencionando qual filtro bloqueou",
  "disclaimer": "Este conteúdo é educacional e não constitui recomendação de investimento.",
  "score_confianca": 0-100
}}

Se não adequado para swing, preencha swing_trade como null.
Se não adequado para day trade (adequado_day=false), OMITA o campo day_trade completamente — não inclua null.
RETORNE APENAS O JSON."""


def _fetch_fundamentals_and_news(ticker: str) -> Dict[str, Any]:
    """Fetches fundamentals and recent news for a ticker via yfinance."""
    try:
        t = yf.Ticker(ticker)
        info = t.info or {}
        news = t.news or []

        fundamentals = {
            "pe_ratio":    info.get("trailingPE") or info.get("forwardPE"),
            "eps":         info.get("trailingEps") or info.get("forwardEps"),
            "roe":         info.get("returnOnEquity"),
            "market_cap":  info.get("marketCap"),
            "sector":      info.get("sector") or info.get("industry"),
            "52w_high":    info.get("fiftyTwoWeekHigh"),
            "52w_low":     info.get("fiftyTwoWeekLow"),
            "avg_volume":  info.get("averageVolume"),
        }

        recent_news = [
            {"title": n.get("title", ""), "publisher": n.get("publisher", "")}
            for n in news[:5]
        ]

        return {"fundamentals": fundamentals, "news": recent_news}
    except Exception as e:
        logger.debug(f"Fundamentals skip {ticker}: {e}")
        return {"fundamentals": {}, "news": []}


SCREENER_AI_MODELS = [
    ("screener_groq",     "groq-primary"),
    ("screener_mistral",  "mistral-primary"),
    ("screener_gemini",   "gemini-primary"),
    ("screener_deepseek", "deepseek-primary"),
]


def _build_mtf_section(hit: Dict[str, Any]) -> str:
    """Formata a seção MTF para o prompt da IA."""
    mtf = hit.get("multi_timeframe")
    confluence = hit.get("mtf_confluence", {})
    if not mtf:
        return "Dados multi-timeframe não disponíveis."

    lines = []
    tf_labels = {"daily": "Diário", "weekly": "Semanal", "monthly": "Mensal"}
    for tf_name, label in tf_labels.items():
        tf_data = mtf.get(tf_name, {})
        if "error" in tf_data:
            lines.append(f"- {label}: {tf_data['error']}")
        else:
            alignment = tf_data.get("alignment", "mixed")
            cross = tf_data.get("recent_cross", "none")
            lines.append(
                f"- {label}: MA9={tf_data.get('ma9')} | MA21={tf_data.get('ma21')} | MA50={tf_data.get('ma50')} | "
                f"Ribbon={alignment} | Cross={cross}"
            )

    if confluence:
        lines.append(f"- Confluência: {confluence.get('description', 'N/A')} | Força: {confluence.get('strength', 'N/A')}")

    return "\n".join(lines)


def _build_trade_prompt(hit: Dict[str, Any], fund_str: str, news_str: str) -> str:
    mtf_section = _build_mtf_section(hit)
    return TRADE_PROMPT.format(
        ticker=hit["ticker"], close=hit["close"],
        asset_type="FII (Fundo Imobiliário)" if hit["ticker"].endswith("11.SA") else "Ação",
        signals="\n".join(f"- {s}" for s in hit["signals"]) or "- Nenhum sinal técnico forte hoje (ativo fora do filtro do screener)",
        rsi=hit["rsi"],
        macd=hit["macd"], macd_signal=hit["macd_signal"],
        ema50=hit.get("ema50") or "N/A",
        ema200=hit.get("ema200") or "N/A",
        trend=hit.get("trend", "indefinido"),
        trend_detail="acima da EMA200" if hit.get("trend") == "alta" else (
                     "abaixo da EMA200" if hit.get("trend") == "baixa" else "em transição"),
        bb_upper=hit.get("bollinger", {}).get("upper", "N/A"),
        bb_middle=hit.get("bollinger", {}).get("middle", "N/A"),
        bb_lower=hit.get("bollinger", {}).get("lower", "N/A"),
        bb_percent_b=hit.get("bollinger", {}).get("percent_b", "N/A"),
        bb_signal=hit.get("bollinger", {}).get("signal", "N/A"),
        vol_today=hit.get("volume", {}).get("today", "N/A"),
        vol_ma20=hit.get("volume", {}).get("ma20", "N/A"),
        vol_relative=hit.get("volume", {}).get("relative", "N/A"),
        vol_strength="(acima da média ✓)" if hit.get("volume", {}).get("above_average") else "(abaixo da média ⚠️)",
        resist_20d=hit.get("pivots", {}).get("resistance_20d", "N/A"),
        support_20d=hit.get("pivots", {}).get("support_20d", "N/A"),
        high_52w=hit.get("pivots", {}).get("high_52w", "N/A"),
        low_52w=hit.get("pivots", {}).get("low_52w", "N/A"),
        fundamentals=fund_str, news=news_str,
        mtf_section=mtf_section,
    )


def _compute_screener_consensus(ai_responses: Dict[str, Dict]) -> Dict[str, Any]:
    """Agrega respostas de múltiplas IAs num consenso para o screener."""
    valid = {k: v for k, v in ai_responses.items() if v and not v.get("error")}
    if not valid:
        return {
            "adequado_swing": False, "adequado_day": False,
            "score_confianca": 0, "motivo_nao_recomendado": "Nenhuma IA retornou com sucesso.",
            "ai_disponiveis": [], "ai_com_erro": list(ai_responses.keys()),
        }

    weights = {k: max(1, v.get("score_confianca", 50)) for k, v in valid.items()}
    total_w = sum(weights.values())
    norm_w = {k: v / total_w for k, v in weights.items()}

    avg_score = round(sum(valid[k].get("score_confianca", 50) * norm_w[k] for k in valid), 1)

    swing_votes = sum(1 for v in valid.values() if v.get("adequado_swing"))
    day_votes = sum(1 for v in valid.values() if v.get("adequado_day"))
    n = len(valid)

    swing_majority = swing_votes > n / 2
    day_majority = day_votes > n / 2

    best_swing = None
    best_score = -1
    for v in valid.values():
        if v.get("adequado_swing") and v.get("score_confianca", 0) > best_score:
            best_score = v["score_confianca"]
            best_swing = v.get("swing_trade")

    best_day = None
    best_score_d = -1
    for v in valid.values():
        if v.get("adequado_day") and v.get("score_confianca", 0) > best_score_d:
            best_score_d = v["score_confianca"]
            best_day = v.get("day_trade")

    all_pos = []
    all_neg = []
    for v in valid.values():
        all_pos.extend(v.get("pontos_positivos", [])[:2])
        all_neg.extend(v.get("pontos_negativos", [])[:2])

    reasons = []
    for v in valid.values():
        r = v.get("motivo_nao_recomendado")
        if r:
            reasons.append(r)

    motivo = None
    if not swing_majority and not day_majority:
        motivo = reasons[0] if reasons else (
            f"Consenso: {swing_votes}/{n} IAs aprovaram swing, {day_votes}/{n} aprovaram day trade — maioria necessária."
        )

    if avg_score < 80 and (swing_majority or day_majority):
        swing_majority = False
        day_majority = False
        motivo = f"Score consenso ({avg_score}%) abaixo do mínimo 80%."

    return {
        "adequado_swing": swing_majority,
        "adequado_day": day_majority,
        "swing_trade": best_swing,
        "day_trade": best_day,
        "score_confianca": avg_score,
        "pontos_positivos": list(dict.fromkeys(all_pos))[:4],
        "pontos_negativos": list(dict.fromkeys(all_neg))[:4],
        "motivo_nao_recomendado": motivo,
        "ai_disponiveis": list(valid.keys()),
        "ai_com_erro": [k for k in ai_responses if k not in valid],
    }


def _apply_confidence_rule(result: Dict[str, Any], cid: str) -> Dict[str, Any]:
    """Confiança < 80 nunca recomenda operação (mesma regra para todas as IAs)."""
    if result.get("score_confianca", 0) < 80 and (result.get("adequado_swing") or result.get("adequado_day")):
        result["adequado_swing"] = False
        result["adequado_day"] = False
        result["motivo_nao_recomendado"] = f"[{cid}] Confiança insuficiente ({result.get('score_confianca')}%)."
    return result


async def _analyze_hit_with_ai(hit: Dict[str, Any], extra: Dict[str, Any],
                               use_local: bool = True, user_clients: Dict[str, Any] | None = None) -> Dict[str, Any]:
    """Chama as IAs do consenso em paralelo e agrega os resultados.

    use_local=False: só IAs por API (gateway com chave + Minhas IAs), sem a IA local.
    """
    user_clients = user_clients or {}
    fund = extra.get("fundamentals", {})
    news = extra.get("news", [])
    fund_str = "\n".join(f"- {k}: {v}" for k, v in fund.items() if v is not None) or "Não disponível"
    news_str = "\n".join(f"- {n['title']} ({n['publisher']})" for n in news) or "Sem notícias recentes"
    prompt = _build_trade_prompt(hit, fund_str, news_str)

    individual: Dict[str, Dict] = {}

    async def _call_user(cid: str, client) -> Dict[str, Any]:
        res = await client.analyze(prompt)
        if res.get("success"):
            for k in ("success", "usage"):
                res.pop(k, None)
            return _apply_confidence_rule(res, cid)
        return {"error": res.get("error", "unknown"), "ia": cid, "ia_nome": res.get("ia_nome")}

    if os.environ.get("LITELLM_API_URL", ""):
        from backend.ai_engine.litellm_client import LiteLLMClient, gateway_model_configured

        async def _call_ai(client_id: str, model_name: str):
            # timeout 360s (janela 300 + folga): bounds leftover time after phase.
            client = LiteLLMClient(model_name=model_name, client_id=client_id, timeout=360)
            try:
                result = await client.analyze(prompt)
                if result and result.get("success"):
                    result.pop("success", None)
                    if result.get("score_confianca", 0) < 80:
                        if result.get("adequado_swing") or result.get("adequado_day"):
                            result["adequado_swing"] = False
                            result["adequado_day"] = False
                            result["motivo_nao_recomendado"] = (
                                f"[{client_id}] Confiança insuficiente ({result.get('score_confianca')}%)."
                            )
                    return result
                return {"error": result.get("error", "unknown"), "ia": client_id}
            except Exception as e:
                logger.warning(f"AI {client_id} failed for {hit['ticker']}: {e}")
                return {"error": str(e), "ia": client_id}

        tasks = [(cid, asyncio.create_task(_call_ai(cid, mn)))
                 for cid, mn in SCREENER_AI_MODELS if gateway_model_configured(mn)]
        tasks += [(cid, asyncio.create_task(_call_user(cid, cl))) for cid, cl in user_clients.items()]

        # GRATUIDADE_IA: caminho DIRETO ao Ollama (sem proxy LiteLLM) como membro
        # extra. Proxied `ollama-qwen25` aborta >60s E compete pela FIFO do Ollama
        # com o direto; só o direto /api/chat é determinístico quando as APIs free
        # estão 429/402.
        async def _call_qwen_direct():
            import httpx
            from backend.ai_engine.litellm_client import SYSTEM_PROMPT as _SCREEN_SYS_PROMPT
            from backend.ai_engine.validation import clean_json
            raw = ""
            # Timeout DEVE ser menor que a janela do consenso do screener (300s)
            # para não virar trabalho fantasma. 270s = 300s - 30s de folga.
            _QWEN_SCREEN_TIMEOUT = 270
            try:
                async with httpx.AsyncClient(timeout=_QWEN_SCREEN_TIMEOUT) as http:
                    r = await http.post(
                        "http://opencode:11434/api/chat",
                        json={
                            "model": "qwen2.5:3b",
                            "messages": [
                                {"role": "system", "content": _SCREEN_SYS_PROMPT},
                                {"role": "user", "content": prompt},
                            ],
                            "stream": False,
                            "format": "json",
                            "options": {"temperature": 0.3, "num_predict": 4096},
                        },
                    )
                    r.raise_for_status()
                    raw = r.json().get("message", {}).get("content", "")
                parsed = json.loads(clean_json(raw))
                if isinstance(parsed, dict) and parsed:
                    parsed.pop("success", None)
                    if parsed.get("score_confianca", 0) < 80:
                        if parsed.get("adequado_swing") or parsed.get("adequado_day"):
                            parsed["adequado_swing"] = False
                            parsed["adequado_day"] = False
                            parsed["motivo_nao_recomendado"] = (
                                f"[qwen_direct] Confiança insuficiente ({parsed.get('score_confianca')}%)."
                            )
                    return parsed
            except Exception as e:
                logger.warning(f"Screen qwen_direct failed for {hit['ticker']}: {type(e).__name__}: {e} raw={raw[:120]!r}")
            return {"error": "qwen_direct failed", "ia": "qwen_direct"}

        if use_local:
            tasks.append(("qwen_direct", asyncio.create_task(_call_qwen_direct())))
        cid_by_task = {id(tc): c for c, tc in tasks}
        # Wait up to 300s (Ollama local em CPU leva ~40-300s no prompt grande de
        # trade; janela menor corta o modelo local quando as APIs estão 429/402)
        # collecting every result as it arrives. NEVER cancel
        # in-flight tasks: aborting makes the Ollama server keep processing the
        # request (phantom backlog) → timeouts in mass. Leftovers finish on their
        # own within their own httpx timeout.
        pending = {tc for _, tc in tasks}
        loop = asyncio.get_running_loop()
        deadline = loop.time() + (300 if use_local else 150)
        while pending:
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            done, pending = await asyncio.wait(pending, timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                cid = cid_by_task[id(t)]
                try:
                    res = t.result()
                except Exception:
                    res = {"error": "exception", "ia": cid}
                individual[cid] = res
        for cid, _t in tasks:
            individual.setdefault(cid, {"error": "timeout", "ia": cid})

    else:
        import httpx as _httpx
        from backend.ai_engine.validation import clean_json

        system_msg = "Você é um analista financeiro quantitativo sênior. Retorne apenas JSON válido, sem markdown, sem texto adicional."

        if os.environ.get("GROQ_API_KEY", ""):
            try:
                async with _httpx.AsyncClient(timeout=60) as http:
                    r = await http.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
                        json={"model": "openai/gpt-oss-120b",
                              "messages": [{"role": "system", "content": system_msg}, {"role": "user", "content": prompt}],
                              "temperature": 0.2, "response_format": {"type": "json_object"}},
                    )
                    r.raise_for_status()
                    ai_data = json.loads(clean_json(r.json()["choices"][0]["message"]["content"]))
                    ai_data.pop("success", None)
                    individual["groq"] = ai_data
            except Exception as e:
                individual["groq"] = {"error": str(e)}
        for cid, cl in user_clients.items():
            individual[cid] = await _call_user(cid, cl)

    consensus = _compute_screener_consensus(individual)

    return {
        "individual_ais": individual,
        "consensus": consensus,
    }


TOP_ANALISE_COMPLETA = 5   # por bolsa: IA local + APIs; os demais só pelas IAs por API


def _rank_key(hit: Dict[str, Any]):
    return (bool(hit.get("filtro_tecnico")), hit.get("forca_tecnica", 0),
            (hit.get("volume") or {}).get("relative") or 0)


async def run_screener_for_market(market: str) -> Dict[str, Any]:
    """Todos os ativos da bolsa recebem análise de IA.

    Os 5 mais fortes (filtro técnico + força) têm a análise completa, com a IA
    local e as IAs por API. Os demais são analisados só pelas IAs por API
    (gateway com chave e Minhas IAs), que são rápidas; sem nenhuma API
    disponível, ficam só com os indicadores.
    """
    # Drain: market anterior pode deixar leftover (FIFO fantasma no Ollama) — só
    # começa a análise deste mercado com o servidor ocioso (GRATUIDADE_IA).
    from backend.ai_engine.litellm_client import await_ollama_idle
    await await_ollama_idle()
    tickers = MARKET_TICKERS.get(market, [])
    if not tickers:
        return {"market": market, "hits": [], "scanned": 0}

    loop = asyncio.get_running_loop()
    semaphore = asyncio.Semaphore(10)

    async def fetch(ticker):
        async with semaphore:
            return await loop.run_in_executor(None, _screen_ticker, ticker, True)

    results = await asyncio.gather(*[fetch(t) for t in tickers], return_exceptions=True)
    hits = sorted((r for r in results if isinstance(r, dict)), key=_rank_key, reverse=True)
    com_filtro = sum(1 for h in hits if h.get("filtro_tecnico"))

    from backend.ai_engine.user_providers import load_enabled_clients
    from backend.ai_engine.litellm_client import gateway_model_configured
    user_clients = await load_enabled_clients()
    api_disponivel = bool(user_clients) or (
        bool(os.environ.get("LITELLM_API_URL", "")) and any(gateway_model_configured(m) for _, m in SCREENER_AI_MODELS))

    # Fetch fundamentals + news + AI analysis + MTF for hits (parallel)
    if hits:
        logger.info(f"Screener {market}: {len(hits)} hits — fetching MTF + fundamentals + AI analysis...")

        async def enrich(hit, use_local=True):
            # MTF enrichment (weekly + monthly only — daily already in hit via _screen_ticker)
            try:
                mtf_weekly_monthly = await loop.run_in_executor(
                    None, _fetch_mtf_data, hit["ticker"]
                )
                # Daily ribbon is already in hit from _screen_ticker; only add weekly/monthly
                mtf_data = {}
                if hit.get("ma_ribbon"):
                    mtf_data["daily"] = hit["ma_ribbon"]
                for tf in ("weekly", "monthly"):
                    if tf in mtf_weekly_monthly:
                        mtf_data[tf] = mtf_weekly_monthly[tf]
                hit["multi_timeframe"] = mtf_data
                hit["mtf_confluence"] = _assess_mtf_confluence(mtf_data)
            except Exception as e:
                logger.debug(f"MTF enrichment skip {hit['ticker']}: {e}")
                hit["multi_timeframe"] = {}
                hit["mtf_confluence"] = {"score": 0, "alignment": "unavailable", "strength": "sem_confluencia", "description": "Erro MTF"}

            extra = await loop.run_in_executor(None, _fetch_fundamentals_and_news, hit["ticker"])
            ai    = await _analyze_hit_with_ai(hit, extra, use_local=use_local, user_clients=user_clients)
            hit["nivel_analise"] = "completa" if use_local else "api"
            if ai and ai.get("consensus"):
                consensus = ai["consensus"]
                for trade_key in ("swing_trade", "day_trade"):
                    trade = consensus.get(trade_key)
                    if isinstance(trade, dict):
                        consensus[trade_key] = validate_trade_consistency(trade)
                hit["ai_analysis"] = consensus
                hit["individual_ais"] = ai.get("individual_ais", {})
            else:
                hit["ai_analysis"] = ai
                hit["individual_ais"] = {}
            hit["fundamentals"] = extra.get("fundamentals", {})
            return hit

        # GRATUIDADE_IA: modelos locais (Ollama) são single-thread em CPU —
        # hits em paralelo disputam o worker e estouram as janelas de consenso.
        ai_semaphore = asyncio.Semaphore(1)  # 1 ativo com IA local por vez
        api_semaphore = asyncio.Semaphore(2)  # APIs: 2 por vez, para respeitar limites por minuto

        async def enrich_limited(hit):
            async with ai_semaphore:
                return await enrich(hit)

        async def enrich_api(hit):
            async with api_semaphore:
                return await enrich(hit, use_local=False)

        principais = hits[:TOP_ANALISE_COMPLETA]
        restantes = hits[TOP_ANALISE_COMPLETA:]
        principais = list(await asyncio.gather(*[enrich_limited(h) for h in principais]))
        if restantes and api_disponivel:
            logger.info(f"Screener {market}: {len(restantes)} ativos restantes — análise pelas IAs por API")
            restantes = list(await asyncio.gather(*[enrich_api(h) for h in restantes]))
        else:
            for h in restantes:
                h["nivel_analise"] = "sem_ia"
        hits = principais + restantes

    logger.info(f"Screener {market}: {len(hits)} ativos analisados ({com_filtro} no filtro técnico) / {len(tickers)} na lista")
    return {"market": market, "hits": list(hits), "scanned": len(tickers),
            "com_filtro": com_filtro, "analise_completa": min(TOP_ANALISE_COMPLETA, len(hits))}


async def run_all_screeners() -> Dict[str, Any]:
    """Runs screener for all 6 markets, serial (Ollama local single-thread)."""
    markets = list(MARKET_TICKERS.keys())
    sem = asyncio.Semaphore(1)
    async def _limited(m):
        async with sem:
            return await run_screener_for_market(m)
    results = await asyncio.gather(*[_limited(m) for m in markets])
    return {r["market"]: r for r in results}
