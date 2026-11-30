"""
On-demand news fetcher + AI summarizer per market.
Uses NewsAPI for headlines, LiteLLM (or Groq fallback) for economic impact summary.
"""

import json
import os
import re
import asyncio
import httpx
import logging
from typing import List, Dict, Any
from xml.etree import ElementTree

from backend.config import settings

logger = logging.getLogger(__name__)

SUMMARY_FAILURE = "Não foi possível gerar o resumo no momento."


def _looks_like_json(text: str) -> bool:
    """Detecta JSON mesmo quando o modelo embrulha a resposta em ```json."""
    candidate = re.sub(r"^```(?:json)?\s*", "", (text or "").strip(), flags=re.IGNORECASE)
    return candidate.startswith("{") or candidate.startswith("[")


def _sanitize_summary(text: str) -> str:
    """Garante que só o resumo em texto seja persistido.

    Modelos locais às vezes devolvem um JSON embrulhado em markdown, ou colocam
    outro JSON dentro do campo `resumo`. Se o JSON estiver truncado, devolve
    string vazia para o chamador usar a mensagem de falha — nunca salva o bloco
    cru no relatório.
    """
    summary = (text or "").strip()
    for _ in range(3):
        if not summary:
            return ""
        if not _looks_like_json(summary):
            summary = re.sub(r"^```(?:json)?\s*", "", summary, flags=re.IGNORECASE)
            summary = re.sub(r"\s*```$", "", summary)
            return summary.strip()

        try:
            from backend.ai_engine.validation import clean_json
            parsed = json.loads(clean_json(summary))
        except Exception:
            return ""
        if not isinstance(parsed, dict):
            return ""
        for key in ("resumo", "summary", "text"):
            value = parsed.get(key)
            if isinstance(value, str) and value.strip():
                summary = value.strip()
                break
        else:
            return ""
    return "" if _looks_like_json(summary) else summary

# Limita quantos mercados rodam a sumarização de IA ao mesmo tempo.
# =1: o Ollama local é single-thread (1 modelo, 1 request por vez); com 2
# mercados, o segundo espera na fila e estoura a janela de consenso. Serial
# garante que cada mercado use o modelo local sem contenção → nunca falta resumo.
NEWS_AI_SEMAPHORE = asyncio.Semaphore(1)

# Teto de espera do consenso de IA por mercado. Modelos locais em CPU (Ollama)
# levam ~40-50s por resumo com o prompt real (+ retry em texto puro se o JSON sair
# truncado); APIs em rate-limit respondem erro rápido. A janela cobre o Ollama
# para nunca faltar resumo.
NEWS_CONSENSUS_MAX_WAIT = 180

NEWSAPI_KEY = os.environ.get("NEWSAPI_KEY", "")
GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")

# NewsAPI country codes
MARKET_TO_COUNTRY = {
    "brasil":     "br",
    "eua":        "us",
    "alemanha":   "de",
    "inglaterra": "gb",
    "japao":      "jp",
    "turquia":    "tr",
    "franca":     "fr",
    "hongkong":   "hk",
    "india":      "in",
    "canada":     "ca",
    "coreia":     "kr",
    "australia":  "au",
}

MARKET_NAMES = {
    "brasil": "Brasil", "eua": "EUA", "alemanha": "Alemanha",
    "inglaterra": "Inglaterra", "japao": "Japão", "turquia": "Turquia",
    "franca": "França", "hongkong": "Hong Kong", "india": "Índia",
    "canada": "Canadá", "coreia": "Coreia do Sul", "australia": "Austrália",
}


# Texto usado só pelos dias simulados antigos (backfill_synthetic_reports). Desde que
# os 12 mercados recebem resumo de IA, a coleta real não usa mais esta frase.
EXTRA_MARKET_SUMMARY = (
    "Manchetes do dia dos principais jornais do país. O resumo por IA cobre "
    "só os 6 mercados principais."
)


async def fetch_market_news(market: str) -> Dict[str, Any]:
    """Fetch top business headlines and return AI summary."""
    country = MARKET_TO_COUNTRY.get(market)
    if not country:
        raise ValueError(f"Mercado desconhecido: {market}")

    articles = await _fetch_headlines(country, market)
    if not articles:
        return {"market": market, "summary": "Sem notícias disponíveis no momento.", "articles": []}

    # IA sob semáforo global — máximo 2 mercados sumarizando em paralelo
    async with NEWS_AI_SEMAPHORE:
        summary = await _summarize(articles, MARKET_NAMES.get(market, market))

    summary = _sanitize_summary(summary)
    if not summary:
        logger.warning(f"News: resumo inválido/JSON cru descartado para {market}")
        summary = SUMMARY_FAILURE

    return {
        "market": market,
        "summary": summary,
        "articles": [
            {"title": a["title"], "source": a.get("source", {}).get("name", ""), "url": a.get("url", "")}
            for a in articles[:NEWS_MAX_ARTICLES]
        ],
    }


# Jornais econômicos por mercado: (nome exibido, URL do feed RSS/Atom).
# Todos são buscados em paralelo e as manchetes são intercaladas entre os
# jornais (uma de cada, depois a segunda de cada...), sem repetição.
# Yahoo fica por último: costuma dar 500.
MARKET_RSS = {
    "brasil": [
        ("Folha Mercado", "https://feeds.folha.uol.com.br/mercado/rss091.xml"),
        ("InfoMoney", "https://www.infomoney.com.br/feed/"),
        ("Valor Econômico", "https://valor.globo.com/rss/valor"),
        ("Estadão Economia", "https://www.estadao.com.br/arc/outboundfeeds/feeds/rss/sections/economia/"),
        ("Exame", "https://exame.com/feed/"),
        ("Money Times", "https://www.moneytimes.com.br/feed/"),
        ("g1 Economia", "https://g1.globo.com/rss/g1/economia/"),
        ("Agência Brasil", "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml"),
    ],
    "eua": [
        ("CNBC", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
        ("WSJ Markets", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain"),
        ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
        ("NYT Business", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^GSPC&region=US&lang=en-US"),
    ],
    "alemanha": [
        ("Handelsblatt", "https://www.handelsblatt.com/contentexport/feed/finanzen"),
        ("FAZ Finanzen", "https://www.faz.net/rss/aktuell/finanzen/"),
        ("Spiegel Wirtschaft", "https://www.spiegel.de/wirtschaft/index.rss"),
        ("Tagesschau Wirtschaft", "https://www.tagesschau.de/wirtschaft/index~rss2.xml"),
        ("DW Business", "https://rss.dw.com/rdf/rss-en-bus"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^GDAXI&region=DE&lang=en-US"),
    ],
    "inglaterra": [
        ("Financial Times", "https://www.ft.com/rss/home"),
        ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml"),
        ("The Guardian Business", "https://www.theguardian.com/uk/business/rss"),
        ("City AM", "https://www.cityam.com/feed/"),
        ("Sky News Business", "https://feeds.skynews.com/feeds/rss/business.xml"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^FTSE&region=GB&lang=en-US"),
    ],
    "japao": [
        # cat5 = economia. O cat6 usado antes trazia notícias gerais e de esporte.
        ("NHK Economia", "https://www.nhk.or.jp/rss/news/cat5.xml"),
        ("Nikkei Asia", "https://asia.nikkei.com/rss/feed/nar"),
        ("The Japan Times", "https://www.japantimes.co.jp/feed/"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^N225&region=JP&lang=en-US"),
    ],
    "turquia": [
        ("Daily Sabah", "https://www.dailysabah.com/rss/economy.xml"),
        ("Hürriyet Daily News", "https://www.hurriyetdailynews.com/rss/economy"),
        ("Anadolu Agency", "https://www.aa.com.tr/en/rss/default?cat=economy"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=XU100.IS&region=TR&lang=en-US"),
    ],
    # Mercados extras
    "franca": [
        ("Le Monde Économie", "https://www.lemonde.fr/economie/rss_full.xml"),
        ("Le Figaro Économie", "https://www.lefigaro.fr/rss/figaro_economie.xml"),
        ("France 24 Business", "https://www.france24.com/en/business/rss"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^FCHI&region=US&lang=en-US"),
    ],
    "hongkong": [
        ("SCMP Business", "https://www.scmp.com/rss/92/feed"),
        ("Hong Kong Free Press", "https://hongkongfp.com/feed/"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^HSI&region=US&lang=en-US"),
    ],
    "india": [
        ("The Economic Times", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
        ("Livemint", "https://www.livemint.com/rss/markets"),
        ("Business Standard", "https://www.business-standard.com/rss/markets-106.rss"),
        ("Moneycontrol", "https://www.moneycontrol.com/rss/marketreports.xml"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^NSEI&region=US&lang=en-US"),
    ],
    "canada": [
        ("The Globe and Mail", "https://www.theglobeandmail.com/arc/outboundfeeds/rss/category/business/"),
        ("CBC Business", "https://www.cbc.ca/webfeed/rss/rss-business"),
        ("BNN Bloomberg", "https://www.bnnbloomberg.ca/arc/outboundfeeds/rss/category/business/?outputType=xml"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^GSPTSE&region=US&lang=en-US"),
    ],
    "coreia": [
        ("The Korea Times", "https://www.koreatimes.co.kr/www/rss/biz.xml"),
        ("Yonhap", "https://en.yna.co.kr/RSS/news.xml"),
        ("Business Korea", "https://www.businesskorea.co.kr/rss/allArticle.xml"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^KS11&region=US&lang=en-US"),
    ],
    "australia": [
        ("ABC Business", "https://www.abc.net.au/news/feed/51892/rss.xml"),
        ("Sydney Morning Herald", "https://www.smh.com.au/rss/business.xml"),
        ("Yahoo Finance", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=^AXJO&region=US&lang=en-US"),
    ],
}

# Manchetes por jornal, total exibido na tela e quantas vão para o resumo da
# IA. O resumo continua pequeno: só as primeiras, que já vêm de jornais
# diferentes por causa da intercalação.
NEWS_PER_SOURCE = 3
NEWS_MAX_ARTICLES = 12
NEWS_SUMMARY_HEADLINES = 6


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_feed(content: bytes, source_name: str) -> List[Dict]:
    """Extrai manchetes de RSS 2.0, RSS 1.0/RDF ou Atom (namespace-agnóstico)."""
    root = ElementTree.fromstring(content)
    entries = [e for e in root.iter() if _local_name(e.tag) in ("item", "entry")]
    articles = []
    for item in entries:
        title = (item.findtext("{*}title") or "").strip()
        if not title:
            continue
        link_el = item.find("{*}link")
        link = ""
        if link_el is not None:
            link = link_el.get("href", "") or (link_el.text or "")
        articles.append({"title": title, "url": link.strip(), "source": {"name": source_name}})
        if len(articles) >= NEWS_PER_SOURCE:
            break
    return articles


async def _fetch_feed(client: httpx.AsyncClient, market: str, source_name: str, url: str) -> List[Dict]:
    try:
        r = await client.get(url)
        r.raise_for_status()
        content = r.content
        if not content or len(content) < 100:
            logger.warning(f"RSS vazio para {market} ({source_name}): {len(content or b'')} bytes")
            return []
        articles = _parse_feed(content, source_name)
        if not articles:
            logger.warning(f"RSS sem itens para {market} ({source_name})")
        return articles
    except Exception as e:
        logger.warning(f"RSS falhou para {market} ({source_name}): {e}")
        return []


def _title_key(title: str) -> str:
    return re.sub(r"\W+", " ", title.lower()).strip()


def _interleave(per_source: List[List[Dict]]) -> List[Dict]:
    """1ª manchete de cada jornal, depois a 2ª de cada... sem títulos repetidos."""
    merged, seen = [], set()
    for rank in range(NEWS_PER_SOURCE):
        for articles in per_source:
            if rank < len(articles):
                key = _title_key(articles[rank]["title"])
                if key and key not in seen:
                    seen.add(key)
                    merged.append(articles[rank])
    return merged[:NEWS_MAX_ARTICLES]


async def _fetch_headlines(country: str, market: str) -> List[Dict]:
    """Fetch from NewsAPI if key present, else free RSS feeds."""
    if NEWSAPI_KEY and "your_key" not in NEWSAPI_KEY:
        try:
            url = "https://newsapi.org/v2/top-headlines"
            params = {"country": country, "category": "business", "pageSize": 5, "apiKey": NEWSAPI_KEY}
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.get(url, params=params)
                r.raise_for_status()
                articles = r.json().get("articles", [])
                if articles:
                    logger.info(f"NewsAPI OK para {market}: {len(articles)} artigos")
                    return articles
                logger.warning(f"NewsAPI retornou vazio para {market}, tentando RSS")
        except Exception as e:
            logger.warning(f"NewsAPI falhou, usando RSS: {e}")

    # RSS: todos os jornais do mercado em paralelo (antes parava no primeiro)
    sources = MARKET_RSS.get(market, [])
    async with httpx.AsyncClient(timeout=10, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}) as client:
        per_source = await asyncio.gather(*[_fetch_feed(client, market, name, url) for name, url in sources])
    articles = _interleave(per_source)
    ok = sum(1 for a in per_source if a)
    if articles:
        logger.info(f"RSS OK para {market}: {len(articles)} manchetes de {ok}/{len(sources)} jornais")
    else:
        logger.warning(f"Todas as fontes RSS falharam para {market} — retornando vazio")
    return articles


async def _summarize(articles: List[Dict], market_name: str) -> str:
    """Summarize headlines using LiteLLM consensus (Groq primary + backups) or Groq fallback."""
    if settings.litellm_api_url:
        # Try consensus first (best quality + backup), fallback to single if needed
        try:
            consensus = await _summarize_with_litellm_consensus(articles, market_name)
            if consensus and "Não foi possível" not in consensus:
                return consensus
        except Exception as e:
            logger.warning(f"News consensus failed for {market_name}: {e} — trying single")
        return await _summarize_with_litellm(articles, market_name)
    return await _summarize_with_groq(articles, market_name)


# News consensus: Groq primary, then Mistral, Gemini, DeepSeek (free tiers) —
# parallel + best selection. Branch GRATUIDADE_IA: OpenRouter removido (402 sem
# créditos); o modelo local qwen2.5 entra SÓ pelo `_call_qwen_direct` (rota
# /api/chat direta ao Ollama): a rota proxied `ollama-qwen25` corta gerações
# >60s de forma não determinística E compete pela fila FIFO do Ollama com o
# direto (que é determinístico) — com os dois ativos o proxy aborta na metade e
# deixa trabalho fantasma que atrasa o direto além da janela.
NEWS_CONSENSUS_MODELS = [
    ("news_groq", "groq-primary"),
    ("news_mistral", "mistral-primary"),
    ("news_gemini", "gemini-primary"),
    ("news_deepseek", "deepseek-primary"),
]


async def _summarize_with_litellm_consensus(articles: List[Dict], market_name: str) -> str:
    """Generate summary via consensus of multiple AIs — Groq primary, backup chain, best selection."""
    import asyncio
    from backend.ai_engine.litellm_client import LiteLLMClient

    headlines = "\n".join(f"- {a['title']}" for a in articles[:NEWS_SUMMARY_HEADLINES] if a.get("title"))
    prompt = f"""Você é um analista econômico. Com base nestas manchetes de {market_name}:

{headlines}

Escreva um resumo de 3 frases sobre o impacto econômico dessas notícias no mercado de {market_name}.
Seja direto e objetivo. Responda em português.

Retorne APENAS JSON:
{{
  "resumo": "seu resumo de 3 frases aqui",
  "impacto": "positivo|neutro|negativo",
  "temas_principais": ["tema1", "tema2"]
}}
RETORNE APENAS O JSON."""

    # Try Groq first (fastest), if fails try others in parallel
    async def _call(client_id: str, model: str) -> str | None:
        # timeout 150s (janela 100 + folga): bounds leftover time after phase.
        client = LiteLLMClient(model_name=model, client_id=client_id, timeout=150)
        try:
            res = await client.summarize(prompt)
            # Filter out failure strings
            if res and "Não foi possível" not in res and "Configure" not in res and len(res.strip()) > 20:
                return res.strip()
            # Fallback: modelo local pode falhar o JSON estrito (truncado) —
            # pede em texto puro e aceita o texto como resumo.
            if "ollama" in model or "opencode" in model:
                plain = await client.summarize_plain(prompt)
                if plain and "Não foi possível" not in plain and len(plain.strip()) > 20:
                    logger.info(f"News {client_id}: JSON falhou, texto puro retornou ({len(plain)} chars)")
                    return plain.strip()
        except Exception as e:
            logger.debug(f"News {client_id} failed: {e}")
        return None

    # Parallel consensus — return the FIRST valid result. Tasks are NEVER
    # cancelled: aborting a request mid-flight makes the Ollama server keep
    # processing it (phantom work) and pile up a backlog that times out
    # everything else. Leftover tasks finish on their own within their httpx
    # timeout and release the semaphore.
    # GRATUIDADE_IA: caminho DIRETO ao Ollama (sem proxy LiteLLM) como membro
    # extra do consenso. As APIs free e o litellm_qwen25 (rota proxied que corta
    # gerações >60s) chegam a falhar TODOS (429/402 + truncamento) — o direto
    # /api/chat com format=json é determinístico e completo.
    async def _call_qwen_direct() -> str | None:
        import httpx
        from backend.ai_engine.litellm_client import SYSTEM_PROMPT as _NEWS_SYS_PROMPT
        from backend.ai_engine.validation import clean_json as _clean_json
        raw = ""
        # Timeout DEVE ser menor que NEWS_CONSENSUS_MAX_WAIT (180s) para não virar
        # trabalho fantasma no Ollama após o deadline do consensus loop.
        # 160s = 180s de janela - 20s de folga para encerrar antes do próximo probe.
        _QWEN_NEWS_TIMEOUT = 160
        try:
            async with httpx.AsyncClient(timeout=_QWEN_NEWS_TIMEOUT) as http:
                r = await http.post(
                    "http://opencode:11434/api/chat",
                    json={
                        "model": "qwen2.5:3b",
                        "messages": [
                            {"role": "system", "content": _NEWS_SYS_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                        "stream": False,
                        "format": "json",
                        "options": {"temperature": 0.3, "num_predict": 1500},
                    },
                )
                r.raise_for_status()
                raw = r.json().get("message", {}).get("content", "")
            parsed = json.loads(_clean_json(raw))
            txt = parsed.get("resumo", "").strip()
            if len(txt) > 20:
                return txt
        except Exception as e:
            logger.debug(f"News qwen_direct failed: {type(e).__name__}: {e} raw={raw[:120]!r}")
        return None

    from backend.ai_engine.litellm_client import gateway_model_configured
    from backend.ai_engine.user_providers import load_enabled_clients

    async def _call_user(client) -> str | None:
        res = await client.analyze(prompt)
        txt = (res.get("resumo") or "").strip() if res.get("success") else ""
        return txt if len(txt) > 20 else None

    tasks = [asyncio.create_task(_call(cid, m)) for cid, m in NEWS_CONSENSUS_MODELS if gateway_model_configured(m)]
    tasks += [asyncio.create_task(_call_user(cl)) for cl in (await load_enabled_clients()).values()]
    tasks.append(asyncio.create_task(_call_qwen_direct()))
    pending = set(tasks)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + NEWS_CONSENSUS_MAX_WAIT
    while pending:
        remaining = deadline - loop.time()
        if remaining <= 0:
            break
        done, pending = await asyncio.wait(pending, timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            try:
                r = t.result()
            except Exception:
                r = None
            if r:
                logger.info(f"News consensus: first success for {market_name} ({len(tasks) - len(pending)}/{len(tasks)} done)")
                return r

    logger.warning(f"News consensus: all {len(tasks)} models failed for {market_name}")
    return "Não foi possível gerar o resumo no momento (timeout)."


async def _summarize_with_litellm(articles: List[Dict], market_name: str) -> str:
    """Use LiteLLM gateway for summarization — single Groq primary with gateway fallback."""
    from backend.ai_engine.litellm_client import LiteLLMClient
    client = LiteLLMClient(model_name="groq-primary", client_id="news_summary")

    headlines = "\n".join(f"- {a['title']}" for a in articles[:NEWS_SUMMARY_HEADLINES] if a.get("title"))
    prompt = f"""Você é um analista econômico. Com base nestas manchetes de {market_name}:

{headlines}

Escreva um resumo de 3 frases sobre o impacto econômico dessas notícias no mercado de {market_name}.
Seja direto e objetivo. Responda em português.

Retorne APENAS JSON:
{{
  "resumo": "seu resumo de 3 frases aqui",
  "impacto": "positivo|neutro|negativo",
  "temas_principais": ["tema1", "tema2"]
}}
RETORNE APENAS O JSON."""

    # Try Groq primary; if it fails the outer _summarize already tried consensus
    # (which includes the Ollama local model). No re-invocation here (would double
    # the wait); the single path is just a last resort for a momentarily healthy API.
    res = await client.summarize(prompt)
    return res


async def _summarize_with_groq(articles: List[Dict], market_name: str) -> str:
    """Fallback: Use Groq/llama directly if LiteLLM not available."""
    if not GROQ_API_KEY or "your_key" in GROQ_API_KEY:
        if not settings.litellm_api_url:
            return "Configure LITELLM_API_URL ou GROQ_API_KEY para obter resumos com IA."
        return "Configure GROQ_API_KEY para obter resumos com IA."

    from groq import AsyncGroq
    headlines = "\n".join(f"- {a['title']}" for a in articles[:NEWS_SUMMARY_HEADLINES] if a.get("title"))

    prompt = f"""Você é um analista econômico. Com base nestas manchetes de {market_name}:

{headlines}

Escreva um resumo de 3 frases sobre o impacto econômico dessas notícias no mercado de {market_name}.
Seja direto e objetivo. Responda em português.

Retorne APENAS JSON:
{{
  "resumo": "seu resumo de 3 frases aqui",
  "impacto": "positivo|neutro|negativo",
  "temas_principais": ["tema1", "tema2"]
}}
RETORNE APENAS O JSON."""

    try:
        client = AsyncGroq(api_key=GROQ_API_KEY)
        completion = await client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=[
                {"role": "system", "content": "Você é um analista econômico sênior. Retorne apenas JSON válido, sem markdown, sem texto adicional."},
                {"role": "user", "content": prompt},
            ],
            temperature=0.3,
            max_tokens=500,
            response_format={"type": "json_object"},
        )
        result = json.loads(completion.choices[0].message.content)
        return result.get("resumo", completion.choices[0].message.content.strip())
    except Exception as e:
        logger.error(f"Erro Groq summary: {e}")
        return "Não foi possível gerar o resumo no momento."
