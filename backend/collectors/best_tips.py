"""
AI Best Tips por mercado — two-phase approach:
  Phase 1: AI selects top 5 ticker candidates per market (no prices needed)
  Phase 2: yfinance fetches real OHLC + RSI/ATR for each candidate
  Phase 3: AI calculates entry/stop/targets anchored to real prices
"""

import asyncio
import json
import logging
import os
from typing import Dict, Any

import numpy as np
import yfinance as yf

from backend.ai_engine.validation import validate_trade_consistency
from backend.config import settings

logger = logging.getLogger(__name__)

MARKET_META = {
    "brasil":     {"flag": "🇧🇷", "name": "Brasil",     "index": "Ibovespa"},
    "eua":        {"flag": "🇺🇸", "name": "EUA",        "index": "S&P 500"},
    "alemanha":   {"flag": "🇩🇪", "name": "Alemanha",   "index": "DAX 40"},
    "inglaterra": {"flag": "🇬🇧", "name": "Inglaterra", "index": "FTSE 100"},
    "japao":      {"flag": "🇯🇵", "name": "Japão",      "index": "Nikkei 225"},
    "turquia":    {"flag": "🇹🇷", "name": "Turquia",    "index": "BIST 100"},
}

# ── Phase 1: select candidates ────────────────────────────────────────────────
SELECTION_PROMPT = """Você é um analista financeiro quantitativo sênior especializado em stock picking multi-mercado.

Analise o mercado de {market_name} ({index}) e selecione os 7 candidatos com as melhores oportunidades assimétricas — tanto para COMPRA (LONG) quanto para VENDA (SHORT) — nos próximos 5-15 dias úteis.

## Dados do mercado hoje:
{market_data}

## Volatilidade:
{vol_data}

## Critérios para COMPRA:
- Setor forte ou resiliente
- MACD Bull Cross ou RSI entre 30-60
- Score ≥ 85 (40% setor + 30% ação + 30% país)

## Critérios para VENDA:
- Setor fraco ou pressionado
- MACD Bear Cross ou RSI > 65
- Score ≥ 85 (40% setor + 30% ação + 30% país)

## Regras gerais:
- Evitar volatilidade extrema (fear_score > 70)
- Distribua entre LONG e SHORT conforme o contexto do mercado — se o mercado está em alta, prefira LONG; se está em baixa ou sobrecomprado, inclua SHORT
- Pelo menos 2 candidatos de cada direção se houver sinais mistos no mercado

Retorne APENAS JSON:
{{
  "resumo_mercado": "1 frase sobre o contexto do mercado hoje",
  "candidatos": [
    {{
      "ticker": "TICKER_YFINANCE",
      "nome": "Nome da empresa",
      "setor": "Setor",
      "score": 0-100,
      "direcao": "compra|venda",
      "tendencia_pais": "alta|lateral|baixa",
      "forca_setor": "forte|neutro|fraco"
    }}
  ]
}}

Use tickers no formato correto para yfinance: PETR4.SA, AAPL, SAP.DE, 7203.T, GARAN.IS, LLOY.L
RETORNE APENAS O JSON."""

# ── Phase 3: trade setup with real prices ─────────────────────────────────────
TRADE_SETUP_PROMPT = """Você é um analista financeiro quantitativo sênior especializado em gestão de risco e execução.

## Ativo: {ticker} — {nome} ({setor})
## Mercado: {market_name} | Score de seleção: {score}
## Direção sugerida: {direcao}

### Preços reais (yfinance):
- Fechamento atual: {close}
- Abertura hoje: {open}
- Máxima 14d: {high_14d}
- Mínima 14d: {low_14d}
- ATR (14 dias): {atr} ({atr_pct}% do preço)
- RSI (14): {rsi}
- MACD: {macd} | Signal: {macd_signal}
- Máxima 52 semanas: {high_52w}
- Mínima 52 semanas: {low_52w}

### Regras obrigatórias (LONG):
- Entrada: próximo suporte ou preço atual ± 0.3%
- Stop: ATR × 1.5 ABAIXO da entrada
- Alvo 1: ATR × 2.5 ACIMA da entrada
- Alvo 2: ATR × 4.0 ACIMA da entrada
- R/R mínimo: 1:2 para recomendar
- Se RSI > 72: NÃO recomendar (sobrecomprado)
- Se ATR% > 5%: NÃO recomendar (volatilidade extrema)
- Se MACD < Signal (MACD Bear Cross ativo): NÃO recomendar LONG — momentum contrário

### Regras obrigatórias (SHORT):
- Entrada: próximo resistência ou preço atual ± 0.3%
- Stop: ATR × 1.5 ACIMA da entrada
- Alvo 1: ATR × 2.5 ABAIXO da entrada
- Alvo 2: ATR × 4.0 ABAIXO da entrada
- R/R mínimo: 1:2 para recomendar
- Se RSI < 30: NÃO recomendar (sobrevendido)
- Se ATR% > 5%: NÃO recomendar (volatilidade extrema)
- Se MACD > Signal (MACD Bull Cross ativo): NÃO recomendar SHORT — momentum contrário

Use as regras da direção "{direcao}" acima. Ignore as regras da direção oposta.

Retorne APENAS JSON:
{{
  "recomendar": true|false,
  "motivo_rejeicao": "se recomendar=false, explique",
  "justificativa": "2 linhas objetivas baseadas nos números acima",
  "direcao": "compra|venda",
  "entrada": 0.00,
  "stop": 0.00,
  "alvo1": 0.00,
  "alvo2": 0.00,
  "risco_retorno": "1:X",
  "horizonte": "X-Y dias úteis"
}}

RETORNE APENAS O JSON."""


# ── Helpers ───────────────────────────────────────────────────────────────────

def _fetch_price_data(ticker: str, market_key: str = "") -> Dict | None:
    """Fetch OHLC + RSI + ATR + MACD for a ticker via yfinance — yfinance noise suppressed."""
    yf_logger = logging.getLogger("yfinance")
    cached_level = yf_logger.level
    yf_logger.setLevel(logging.ERROR)
    try:
        return _fetch_price_data_impl(ticker, market_key)
    finally:
        yf_logger.setLevel(cached_level)


def _normalize_ticker(ticker: str, market_key: str) -> str:
    """Corrige símbolos que o modelo às vezes inventa ('NTT.N', 'SNE.N', 'KDDI.T',
    'TOMY.T', 'TOYOTA'...) para o formato real do Yahoo: mercado japonês → sufixo
    .T (TSE); ADR antigo .N (NYSE) mapeado para o código TSE atual; nome fantasia
    com sufixo .T também é desreferenciado pelo mapa. Sem isso o yfinance retorna
    "No data found" para o mercado inteiro → 0 tips."""
    t = (ticker or "").strip().lstrip("$").strip()
    if not t:
        return t
    low = t.lower()
    if low.endswith(".n"):
        base = low[:-2]
        return JP_TICKER_MAP.get(base, base + ".T" if market_key == "japao" else base + ".N")
    base = low[:-2] if low.endswith(".t") else low
    if base in JP_TICKER_MAP:
        return JP_TICKER_MAP[base]
    if market_key == "japao" and "." not in t:
        return JP_TICKER_MAP.get(low, t + ".T")
    return t


def _ticker_variants(ticker: str, market_key: str) -> list:
    """Uma variante primária + alternativas de fallback por mercado (japão: .T)."""
    t = _normalize_ticker(ticker, market_key)
    out = [t]
    if market_key == "japao":
        base = t[:-2] if t.endswith(".T") else t
        mapped = JP_TICKER_MAP.get(base.lower())
        if mapped and mapped != t:
            out.append(mapped)
    return list(dict.fromkeys(out))


JP_TICKER_MAP = {
    # ADRs antigos (sufixo .N na NYSE, porém não são os atuais da TSE) e nomes
    # comuns → símbolos corretos da Bolsa de Tóquio (.T)
    "ntt": "9433.T", "sony": "6758.T", "sne": "6758.T", "sne.n": "6758.T",
    "toyota": "7203.T", "honda": "7267.T", "kddi": "9433.T", "tomy": "4864.T",
    "panasonic": "6752.T", "softbank": "9984.T", "mufg": "8306.T",
    "rakuten": "4755.T", "nintendo": "7974.T", "mitsubishi ufj": "8306.T",
    "toyota motor": "7203.T",
}

MARKET_FALLBACK_TICKERS = {
    # Por mercado, tickers corretos de primeira linha garantidos no yfinance.
    # Usados quando a IA inventa símbolos irreconhecíveis e nenhum preço resolve.
    "brasil": [
        ("PETR4.SA", "Petrobras"), ("VALE3.SA", "Vale"), ("ITUB4.SA", "Itaú"),
        ("BBDC4.SA", "Bradesco"), ("ABEV3.SA", "Ambev"), ("WEGE3.SA", "WEG"),
        ("EMBR3.SA", "Embraer"),
    ],
    "eua": [
        ("AAPL", "Apple"), ("MSFT", "Microsoft"), ("NVDA", "NVIDIA"),
        ("AMZN", "Amazon"), ("GOOGL", "Alphabet"), ("META", "Meta"),
        ("TSLA", "Tesla"),
    ],
    "alemanha": [
        ("ALV.DE", "Allianz"), ("SAP.DE", "SAP"), ("SIE.DE", "Siemens"),
        ("MBG.DE", "Mercedes-Benz"), ("VOW3.DE", "Volkswagen"), ("BAS.DE", "BASF"),
        ("BMW.DE", "BMW"),
    ],
    "inglaterra": [
        ("SHEL.L", "Shell"), ("AZN.L", "AstraZeneca"), ("ULVR.L", "Unilever"),
        ("HSBA.L", "HSBC"), ("BARC.L", "Barclays"), ("VOD.L", "Vodafone"),
        ("BP.L", "BP"),
    ],
    "japao": [
        ("7203.T", "Toyota Motor"), ("6758.T", "Sony Group"), ("9433.T", "NTT"),
        ("8306.T", "Mitsubishi UFJ"), ("9984.T", "SoftBank Group"),
        ("7974.T", "Nintendo"), ("7267.T", "Honda Motor"),
    ],
    "turquia": [
        ("THYAO.IS", "Turkish Airlines"), ("KCHOL.IS", "Koç Holding"),
        ("SAHOL.IS", "Sabancı Holding"), ("AKBNK.IS", "Akbank"),
        ("ISCTR.IS", "İş Bankası"), ("TUPRS.IS", "Tüpraş"),
        ("BIMAS.IS", "BİM"),
    ],
}
def _fetch_price_data_impl(ticker: str, market_key: str = "") -> Dict | None:
    """Fetch OHLC + RSI + ATR + MACD for a ticker via yfinance — with retry + fallback de formato."""
    import time
    hist = None
    for tk in _ticker_variants(ticker, market_key):
        for attempt in range(2):
            try:
                hist = yf.Ticker(tk).history(period="3mo", interval="1d", auto_adjust=True)
                if hist.empty:
                    logger.debug(f"best_tips {tk} empty (variant attempt {attempt+1}) — retrying")
                    time.sleep(1 + attempt)
                    continue
                break
            except Exception as e:
                is_transient = any(k in str(e).lower() for k in ("could not resolve", "name or service", "timeout", "temporarily", "connection", "curl"))
                if is_transient and attempt < 2:
                    logger.debug(f"best_tips {tk} transient (attempt {attempt+1}): {e} — retrying")
                    time.sleep(1 + attempt)
                    continue
                logger.debug(f"price_data skip {tk}: {e}")
                hist = None
                break
        if hist is not None and not hist.empty:
            break
    try:
        if hist is None or hist.empty or len(hist) < 30:
            return None
        closes = hist["Close"].dropna().values.astype(float)
        highs  = hist["High"].dropna().values.astype(float)
        lows   = hist["Low"].dropna().values.astype(float)

        # RSI
        delta = np.diff(closes)
        gain = np.where(delta > 0, delta, 0.0)
        loss = np.where(delta < 0, -delta, 0.0)
        period = 14
        avg_gain = np.mean(gain[:period])
        avg_loss = np.mean(loss[:period])
        for i in range(period, len(gain)):
            avg_gain = (avg_gain * (period - 1) + gain[i]) / period
            avg_loss = (avg_loss * (period - 1) + loss[i]) / period
        rsi = round(100 - (100 / (1 + avg_gain / avg_loss)), 2) if avg_loss else 100.0

        # ATR (14)
        tr = np.maximum(
            highs[1:] - lows[1:],
            np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1]))
        )
        atr = float(np.mean(tr[-14:]))
        atr_pct = round(atr / closes[-1] * 100, 2)

        # MACD
        def ema(arr, span):
            k = 2 / (span + 1)
            r = [arr[0]]
            for v in arr[1:]: r.append(v * k + r[-1] * (1 - k))
            return np.array(r)
        macd_line = ema(closes, 12) - ema(closes, 26)
        signal_line = ema(macd_line, 9)

        info = yf.Ticker(ticker).info or {}

        return {
            "close":     round(float(closes[-1]), 4),
            "open":      round(float(hist["Open"].iloc[-1]), 4),
            "high_14d":  round(float(np.max(highs[-14:])), 4),
            "low_14d":   round(float(np.min(lows[-14:])), 4),
            "atr":       round(atr, 4),
            "atr_pct":   atr_pct,
            "rsi":       rsi,
            "macd":      round(float(macd_line[-1]), 6),
            "macd_signal": round(float(signal_line[-1]), 6),
            "high_52w":  info.get("fiftyTwoWeekHigh"),
            "low_52w":   info.get("fiftyTwoWeekLow"),
        }
    except Exception as e:
        logger.debug(f"price_data skip {ticker}: {e}")
        return None


BEST_TIPS_CONSENSUS_MODELS = [
    ("tips_groq", "groq-primary"),
    ("tips_mistral", "mistral-primary"),
    ("tips_gemini", "gemini-primary"),
    ("tips_deepseek", "deepseek-primary"),
    # tips_qwen25 REMOVIDO: a rota LiteLLM→Ollama corta gerações >60s de forma
    # NÃO determinística (abort na metade do JSON → "all 5 failed"). O qwen local
    # entra pelo `_call_qwen_direct` (chamada /api/chat direta, sem proxy), que é
    # determinística e completa em até ~480s. As APIs ficam por aqui (respondem
    # 429 rápido quando no rate-limit — sem custo de espera).
]


async def _call_ai(prompt: str) -> dict | None:
    """LiteLLM consensus if available (Groq primary + backup chain, best selection), else Mistral → Groq fallback."""
    if settings.litellm_api_url or os.environ.get("LITELLM_API_URL", ""):
        # Try consensus first — parallel multiple AIs, best selection, backup if Groq fails
        try:
            consensus = await _call_ai_consensus(prompt)
            if consensus:
                return consensus
        except Exception as e:
            logger.warning(f"best_tips consensus failed: {e} — trying single Groq")
        try:
            from backend.ai_engine.litellm_client import LiteLLMClient
            client = LiteLLMClient(model_name="groq-primary", client_id="best_tips")
            result = await client.analyze(prompt)
            if result and result.get("success"):
                result.pop("success", None)
                result.pop("usage", None)
                result.pop("ia", None)
                return result
        except Exception as e:
            logger.warning(f"best_tips LiteLLM single failed: {e} — falling back to Mistral/Groq")
    result = await _call_mistral(prompt) or await _call_groq(prompt)
    return result


async def _call_ai_consensus(prompt: str) -> dict | None:
    """Parallel consensus across multiple AIs — Groq primary, backup chain, select best valid."""
    import asyncio as _asyncio
    import httpx as _httpx
    from backend.ai_engine.litellm_client import LiteLLMClient, SYSTEM_PROMPT
    from backend.ai_engine.validation import clean_json

    async def _call(cid: str, model: str) -> dict | None:
        # timeout 480s (janela 600 - 120s folga): limita quanto tempo o Ollama segue
        # gerando para esta task após o fim da fase (leftover) — não deixa vazar
        # trabalho abandonado para a próxima fase.
        client = LiteLLMClient(model_name=model, client_id=cid, timeout=480)
        try:
            res = await client.analyze(prompt)
            if res and res.get("success"):
                res.pop("success", None)
                res.pop("usage", None)
                res.pop("ia", None)
                # Basic validation: must have expected keys
                if isinstance(res, dict) and (res.get("candidatos") is not None or res.get("recomendar") is not None or res.get("resumo_mercado") is not None):
                    return res
                # For generic prompts, accept any non-empty dict
                if isinstance(res, dict) and len(res) > 0:
                    return res
        except Exception as e:
            logger.debug(f"best_tips {cid} failed: {e}")
        return None

    async def _call_qwen_direct() -> dict | None:
        # GRATUIDADE_IA: caminho DIRETO ao Ollama (sem passar pelo proxy LiteLLM).
        # O proxy aplica timeout ~60s na rota ollama em condições de carga e corta
        # a resposta a meio do JSON (truncamento → JSONDecodeError → "all 5
        # failed"). Chamada direta /api/chat com format=json completa (444s+).
        # Timeout DEVE ser menor que a janela do consenso (600s) para não virar
        # trabalho fantasma no Ollama após o deadline. 570s = 600s - 30s de folga.
        _QWEN_TIPS_TIMEOUT = 570
        try:
            async with _httpx.AsyncClient(timeout=_QWEN_TIPS_TIMEOUT) as h:
                r = await h.post(
                    "http://opencode:11434/api/chat",
                    json={
                        "model": "qwen2.5:3b",
                        "messages": [
                            {"role": "system", "content": SYSTEM_PROMPT},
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
                return parsed
        except Exception as e:
            snippet = raw[:160] if raw else "<sem raw>"
            logger.warning(f"best_tips qwen_direct failed: {type(e).__name__}: {e} (prompt={len(prompt)}ch raw={snippet!r})")
        return None

    # Parallel consensus, first valid result wins. NEVER cancel in-flight tasks.
    # (Aborting makes the Ollama server keep processing the request → phantom
    # backlog → timeouts in mass. Leftovers finish on their own within their own
    # httpx timeout.) Janela 420s: qwen2.5:3b em CPU já levou 7m24s na seleção
    # real; o drain entre mercados evita a espera em fila, mas a geração em si
    # precisa caber na janela.
    from backend.ai_engine.litellm_client import gateway_model_configured
    from backend.ai_engine.user_providers import load_enabled_clients

    async def _call_user(client) -> dict | None:
        res = await client.analyze(prompt)
        if res.get("success"):
            for k in ("success", "usage", "ia", "ia_nome"):
                res.pop(k, None)
            return res or None
        return None

    tasks = [_asyncio.create_task(_call(cid, m)) for cid, m in BEST_TIPS_CONSENSUS_MODELS if gateway_model_configured(m)]
    tasks += [_asyncio.create_task(_call_user(cl)) for cl in (await load_enabled_clients()).values()]
    tasks.append(_asyncio.create_task(_call_qwen_direct()))
    total = len(tasks)
    pending = set(tasks)
    loop = _asyncio.get_running_loop()
    deadline = loop.time() + 600
    while pending:
        remaining = deadline - loop.time()
        if remaining <= 0:
            break
        done, pending = await _asyncio.wait(pending, timeout=remaining, return_when=_asyncio.FIRST_COMPLETED)
        for t in done:
            try:
                res = t.result()
            except Exception:
                res = None
            if res:
                logger.info(f"best_tips consensus: first success ({total - len(pending)}/{total} done)")
                return res

    logger.warning(f"best_tips consensus: all {total} failed")
    return None


async def _call_mistral(prompt: str) -> dict | None:
    api_key = os.environ.get("MISTRAL_API_KEY", "")
    if not api_key or "your_key" in api_key:
        return None
    for attempt in range(2):
        try:
            from mistralai.client.sdk import Mistral
            client = Mistral(api_key=api_key)
            r = await client.chat.complete_async(
                model="mistral-small-latest",
                messages=[
                    {"role": "system", "content": "Analista financeiro sênior. Retorne apenas JSON válido, sem markdown, sem texto adicional."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.3, max_tokens=2048,
                response_format={"type": "json_object"},
            )
            from backend.ai_engine.validation import clean_json
            return json.loads(clean_json(r.choices[0].message.content))
        except Exception as e:
            if "429" in str(e) and attempt == 0:
                logger.warning(f"Mistral rate limit, waiting 10s...")
                await asyncio.sleep(10)
                continue
            logger.warning(f"Mistral: {e}")
            return None


async def _call_groq(prompt: str) -> dict | None:
    api_key = os.environ.get("GROQ_API_KEY", "")
    if not api_key or "your_key" in api_key:
        return None
    for attempt in range(2):
        try:
            import httpx
            async with httpx.AsyncClient(timeout=60) as http:
                r = await http.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}"},
                    json={
                        "model": "openai/gpt-oss-120b",
                        "messages": [
                            {"role": "system", "content": "Você é um analista financeiro quantitativo sênior. Retorne apenas JSON válido, sem markdown, sem texto adicional."},
                            {"role": "user", "content": prompt},
                        ],
                        "temperature": 0.2, "max_tokens": 2048,
                        "response_format": {"type": "json_object"},
                    },
                )
                r.raise_for_status()
                from backend.ai_engine.validation import clean_json
                return json.loads(clean_json(r.json()["choices"][0]["message"]["content"]))
        except Exception as e:
            if "429" in str(e) and attempt == 0:
                logger.warning(f"Groq rate limit, waiting 15s...")
                await asyncio.sleep(15)
                continue
            logger.warning(f"Groq: {e}")
            return None


# ── Main entry ────────────────────────────────────────────────────────────────

async def run_best_tips(market_data: Dict[str, Any], volatility_data: Dict[str, Any]) -> Dict[str, Any]:
    """Run two-phase best tips for all 6 markets — serial per market (Ollama
    local é single-thread em CPU; paralelizar disputa o modelo e estoura as
    janelas de consenso → tips faltando)."""
    semaphore = asyncio.Semaphore(1)

    async def _run_mk(mk, meta):
        async with semaphore:
            return await _run_for_market(mk, meta, market_data, volatility_data)

    tasks = [
        _run_mk(mk, meta)
        for mk, meta in MARKET_META.items()
    ]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    by_market = {}
    for mk, result in zip(MARKET_META.keys(), results):
        if isinstance(result, Exception):
            logger.error(f"best_tips {mk}: {result}")
            by_market[mk] = {"error": str(result), "tips": [], **MARKET_META[mk]}
        else:
            by_market[mk] = result

    return {"by_market": by_market}


async def _run_for_market(market_key: str, meta: dict, market_data: dict, volatility_data: dict) -> dict:
    # Drain antes de cada mercado: os setups de trade do mercado anterior podem
    # ainda estar na fila do Ollama (FIFO fantasma); começar com o servidor ocioso
    # garante que a seleção deste mercado não estoure timeout na espera.
    from backend.ai_engine.litellm_client import await_ollama_idle
    await await_ollama_idle()
    loop = asyncio.get_running_loop()

    # Compact context for phase 1
    mdata = market_data.get(market_key, {})
    vdata = volatility_data.get(market_key, {})
    indices = {
        k: {f: v[f] for f in ("current", "change_pct") if f in v}
        for k, v in mdata.get("indices", {}).items() if "error" not in v
    }
    vol_summary = {
        "annual_pct": vdata.get("volatility", {}).get("annual_pct"),
        "fear_score": vdata.get("volatility", {}).get("fear_score"),
        "risk_level": vdata.get("volatility", {}).get("risk_level"),
        "returns":    vdata.get("returns", {}),
    }

    # ── Phase 1: AI selects candidates ───────────────────────────────
    selection = await _call_ai(SELECTION_PROMPT.format(
        market_key=market_key,
        market_name=meta["name"],
        index=meta["index"],
        flag=meta["flag"],
        market_data=json.dumps({"indices": indices}, ensure_ascii=False, separators=(",", ":")),
        vol_data=json.dumps(vol_summary, ensure_ascii=False, separators=(",", ":")),
    ))

    if not selection or not selection.get("candidatos"):
        return {"market_key": market_key, "flag": meta["flag"], "pais": meta["name"], "tips": [], "resumo_mercado": ""}

    candidatos = selection["candidatos"][:7]
    resumo_mercado = selection.get("resumo_mercado", "")

    # ── Phase 2: fetch real prices in parallel (thread pool) ─────────
    # IMPORTANTE: yfinance NÃO tem timeout de socket; sob throttling do Yahoo o
    # download() pode travar para SEMPRE na thread e travar o event loop (mercado
    # congelado, sem logs). Cada fetch é limitado a 45s — hang vira candidato sem
    # preço (None → pulado) em vez de travar o pipeline inteiro.
    async def _fetched(c):
        try:
            return await asyncio.wait_for(
                loop.run_in_executor(None, _fetch_price_data, c["ticker"], market_key),
                timeout=45,
            )
        except (TimeoutError, asyncio.TimeoutError) as exc:
            logger.warning(f"yfinance timeout em {c.get('ticker')}: {exc}")
            return None

    price_results = await asyncio.gather(*[
        _fetched(c) for c in candidatos
    ])
    resolved = lambda pr: sum(p is not None for p in pr)

    # Throttle-recovery: se TODOS os candidatos vieram sem preço (ex.: Yahoo
    # "No data found" transitório — já ocorreu com 7203.T/6758.T válidos e o
    # mesmo fetch funcionou minutos depois), espera 20s e tenta de novo em vez
    # de devolver o mercado com 0 tips (o retry por ticker só cobre 3s).
    if resolved(price_results) < 2:
        logger.warning(f"best_tips {market_key}: só {resolved(price_results)}/{len(candidatos)} preços na 1ª — "
                       f"aguardando 20s p/ throttling do Yahoo e refazendo ({len(candidatos)} tickers)")
        await asyncio.sleep(20)
        price_results = await asyncio.gather(*[_fetched(c) for c in candidatos])

    # Fallback de blue-chips por mercado: quando o modelo inventa tickers
    # irreconhecíveis (japão: "NTT.N"/"SNE.N"/"YMLP.TO"... yfinance "No data
    # found") e o retry não resolve, substitui os candidatos inválidos pelos
    # tickers corretos de primeira linha do mercado — com preços reais o
    # consenso de setup ainda produz tips válidas.
    if resolved(price_results) < 2:
        fb = MARKET_FALLBACK_TICKERS.get(market_key)
        if fb:
            logger.warning(f"best_tips {market_key}: tickers da IA não resolvem — "
                           f"usando fallback blue-chips {[t for t, _ in fb]}")
            candidatos = [{"ticker": t, "nome": n, "setor": "Blue chips", "score": 70, "direcao": "compra", "fallback": True} for t, n in fb]
            price_results = await asyncio.gather(*[_fetched(c) for c in candidatos])

    # ── Phase 3: AI trade setup per candidate (with real prices) ─────
    semaphore = asyncio.Semaphore(3)

    async def build_tip(candidate, prices):
        if not prices:
            return None
        direcao = candidate.get("direcao", "compra")
        # Hard filter before calling AI — direction-aware
        if direcao == "venda":
            if prices["rsi"] < 30 or prices["atr_pct"] > 5:
                logger.debug(f"Filtered short {candidate['ticker']}: RSI={prices['rsi']} ATR%={prices['atr_pct']}")
                return None
        else:
            if prices["rsi"] > 72 or prices["atr_pct"] > 5:
                logger.debug(f"Filtered long {candidate['ticker']}: RSI={prices['rsi']} ATR%={prices['atr_pct']}")
                return None

        async with semaphore:
            setup = await _call_ai(TRADE_SETUP_PROMPT.format(
                direcao=direcao,
                ticker=candidate["ticker"],
                nome=candidate["nome"],
                setor=candidate["setor"],
                market_name=meta["name"],
                score=candidate["score"],
                close=prices["close"],
                open=prices["open"],
                high_14d=prices["high_14d"],
                low_14d=prices["low_14d"],
                atr=prices["atr"],
                atr_pct=prices["atr_pct"],
                rsi=prices["rsi"],
                macd=prices["macd"],
                macd_signal=prices["macd_signal"],
                high_52w=prices.get("high_52w", "N/A"),
                low_52w=prices.get("low_52w", "N/A"),
            ))

        if not setup or not setup.get("recomendar"):
            return None

        setup = validate_trade_consistency(setup)
        if not setup.get("consistente"):
            logger.debug(f"Trade setup inconsistent for {candidate['ticker']}: stop/entry/target mismatch")
            return None

        return {
            "ticker":        candidate["ticker"],
            "nome":          candidate["nome"],
            "setor":         candidate["setor"],
            "score":         candidate["score"],
            # True = ativo da lista fixa de blue-chips, não escolhido pela IA
            "fallback":      bool(candidate.get("fallback")),
            "tendencia_pais": candidate.get("tendencia_pais"),
            "forca_setor":   candidate.get("forca_setor"),
            "justificativa": setup.get("justificativa", "") if isinstance(setup.get("justificativa"), str) else " ".join(setup.get("justificativa", [])),
            "direcao":       setup.get("direcao", direcao),
            "entrada":       setup.get("entrada"),
            "stop":          setup.get("stop"),
            "alvo1":         setup.get("alvo1"),
            "alvo2":         setup.get("alvo2"),
            "risco_retorno": setup.get("risco_retorno"),
            "horizonte":     setup.get("horizonte"),
            # Real price snapshot
            "preco_atual":   float(prices["close"]),
            "rsi":           float(prices["rsi"]),
            "atr_pct":       float(prices["atr_pct"]),
        }

    tip_results = await asyncio.gather(*[
        build_tip(c, p) for c, p in zip(candidatos, price_results)
    ])

    tips = [t for t in tip_results if t is not None][:5]

    # Failsafe pós-fase 3: se o mercado ainda está com 0 tips mesmo com preços
    # reais (setups "sucedem" mas `recomendar`/consistência filtram tudo — ocorre
    # com japão: tickers validados + consenso 5/5 e mesmo assim 0), roda os
    # tickers blue-chips corretos do mercado para garantir cobertura em vez de
    # devolver mercado vazio.
    if not tips:
        fb = MARKET_FALLBACK_TICKERS.get(market_key)
        if fb:
            logger.warning(f"best_tips {market_key}: 0 tips da IA — refazendo com "
                           f"fallback blue-chips {[t for t, _ in fb]}")
            fb_candidates = [{"ticker": t, "nome": n, "setor": "Blue chips", "score": 70, "direcao": "compra", "fallback": True} for t, n in fb]
            fb_prices = await asyncio.gather(*[_fetched(c) for c in fb_candidates])
            fb_tips = await asyncio.gather(*[
                build_tip(c, p) for c, p in zip(fb_candidates, fb_prices)
            ])
            tips = [t for t in fb_tips if t is not None][:5]

    return {
        "market_key":     market_key,
        "flag":           meta["flag"],
        "pais":           meta["name"],
        "resumo_mercado": resumo_mercado,
        "tips":           tips,
    }
