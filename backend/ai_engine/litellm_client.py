"""
Cliente unificado para LiteLLM Gateway.

Substitui os 7 clientes individuais (Claude, Mistral, Gemini, Groq, DeepSeek,
OpenRouter, OpenCode) por um único cliente OpenAI-compatible que aponta para
o LiteLLM proxy.

O LiteLLM gerencia:
- Fallback entre providers
- Retry com backoff
- Rate limiting
- Cost tracking
"""

import asyncio
import json
import os
import logging
import re
from typing import Dict, Any, Optional

import httpx

from backend.config import settings

logger = logging.getLogger(__name__)


def _looks_like_json(text: str) -> bool:
    """Detecta JSON mesmo quando a resposta vem cercada por ```json."""
    stripped = re.sub(r"^```(?:json)?\s*", "", (text or "").strip(), flags=re.IGNORECASE)
    return stripped.startswith("{") or stripped.startswith("[")


def _repair_json(s: str) -> Optional[str]:
    """Tenta recuperar JSON truncado/cortado no meio (comum em modelos locais em CPU
    que param de gerar no meio do objeto). Retorna o maior sub-json parseável."""
    s = (s or "").strip()
    l = s.find("{")
    if l == -1:
        return None
    r = s.rfind("}")
    if r > l:
        cand = s[l:r + 1]
        try:
            json.loads(cand)
            return cand
        except Exception:
            pass
    # JSON cortado no meio sem fechamento: remove o último trecho incompleto aos poucos.
    total = len(s) - l
    cut = max(50, total // 10)
    while cut < total:
        cand = s[l:len(s) - cut]
        rr = cand.rfind("}")
        if rr > l:
            cand2 = s[l:rr + 1]
            try:
                json.loads(cand2)
                return cand2
            except Exception:
                pass
        cut *= 2
    return None

# System prompt idêntico ao usado pelos clientes individuais
SYSTEM_PROMPT = (
    "Você é um analista financeiro quantitativo sênior. "
    "Retorne apenas JSON válido, sem markdown, sem texto adicional."
)

# Braçadeira global de concorrência: no máximo N chamadas ao gateway ao mesmo
# tempo em todo o sistema (news, best_tips, screener, orchestrator). Sem isso,
# o pipeline dispara 6 mercados × 5 modelos = 30 chamadas simultâneas, que
# saturam o Ollama local (CPU) e os free tiers das APIs → timeouts em massa.
AI_SEMAPHORE = asyncio.Semaphore(4)


# Modelos do gateway que dependem de uma chave no .env. Sem a chave, a chamada só
# devolve erro 500: melhor não chamar (e não mostrar como "erro" na tela).
GATEWAY_KEYS = {
    "groq": "GROQ_API_KEY",
    "mistral": "MISTRAL_API_KEY",
    "gemini": "GOOGLE_AI_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


def gateway_model_configured(model_name: str) -> bool:
    """True se o modelo do gateway tem a chave de que precisa (ou não precisa de chave)."""
    for prefix, env in GATEWAY_KEYS.items():
        if model_name.startswith(prefix):
            value = os.environ.get(env, "").strip()
            # O Docker Compose passa o comentário da linha do .env como valor
            # ("GROQ_API_KEY=   # free …" chega como "# free …"): isso não é chave.
            return bool(value) and not value.startswith("#")
    return True


async def await_ollama_idle(host: str = "opencode", port: int = 11434, max_wait: float = 120.0, probe_fast_s: float = 8.0) -> bool:
    """Aguarda o servidor Ollama (worker único, CPU) ficar ocioso.

    Requests "abortados" (clientes que deram timeout/cancelaram) continuam sendo
    processados pelo Ollama — e o servidor é uma fila FIFO. Se o próximo trabalho
    (mercado/hit/fase) começa com a fila cheia de trabalho fantasma anterior,
    TODAS as suas chamadas estouram o próprio timeout enquanto esperam na fila →
    análises faltando (GRATUIDADE_IA). Este drain faz um probe de geração com
    timeout curto: se respondido rápido, o servidor está ocioso; senão, espera
    mais um pouco e repete.

    max_wait reduzido para 120s (era 1500s): se o Ollama ainda estiver ocupado
    depois de 2 minutos, prosseguimos mesmo assim — o pipeline não pode ficar
    travado por 25 minutos entre fases quando as APIs externas falham (429/402)
    e o modelo local acumula trabalho fantasma.
    """
    import time as _time
    import httpx as _httpx
    url = f"http://{host}:{port}/api/generate"
    # Ambiente de teste/desenvolvimento sem o container `opencode`: não há nada a
    # drenar — volta imediatamente (senão ficaria em loop até max_wait).
    try:
        await asyncio.wait_for(asyncio.open_connection(host, port), timeout=2)
    except Exception:
        return True
    async with _httpx.AsyncClient() as http:
        start = _time.monotonic()
        while True:
            try:
                t0 = _time.monotonic()
                r = await http.post(url, json={"model": "qwen2.5:3b", "prompt": "ping", "stream": False, "options": {"num_predict": 1}}, timeout=probe_fast_s + 5)
                el = _time.monotonic() - t0
                if r.status_code == 200 and el < probe_fast_s:
                    return True
            except Exception:
                pass
            elapsed = _time.monotonic() - start
            if elapsed > max_wait:
                logger.warning(
                    f"await_ollama_idle: Ollama ainda ocupado após {elapsed:.0f}s — "
                    "prosseguindo para não travar o pipeline (trabalho fantasma será processado em background)"
                )
                return False
            await asyncio.sleep(10)


class LiteLLMClient:
    """Cliente unificado via LiteLLM Gateway (OpenAI-compatible API)."""

    def __init__(self, model_name: str = "groq-primary", client_id: str = "litellm", timeout: Optional[float] = None):
        self.base_url = settings.litellm_api_url.rstrip("/")
        self.model = model_name
        self.client_id = client_id
        # httpx overall timeout. Precisa cobrir o Ollama local em CPU: o prompt
        # de análise do orchestrator (6 mercados) leva 300s+; com timeout menor o
        # cliente corta a chamada antes do modelo terminar → análise faltando.
        # With num_retries=0 no gateway, chamadas de API falham rápido (429/402).
        # Fases com janela curta (news/screener/best_tips) PASSAM um timeout
        # menor (janela + folga): limita quanto tempo uma task "leftover" (que
        # nunca é cancelada) continua consumindo o Ollama após o fim da fase —
        # senão a fase seguinte espera atrás do trabalho abandonado da anterior.
        self.timeout = timeout if timeout is not None else 900
        self._headers = {}
        master_key = settings.litellm_master_key
        if master_key:
            self._headers["Authorization"] = f"Bearer {master_key}"

    async def analyze(self, prompt: str, system_prompt: str | None = None,
                      max_tokens: int = 4096) -> Dict[str, Any]:
        """Envia prompt para LiteLLM e retorna JSON analisado.

        `system_prompt` e `max_tokens` são opcionais para preserve os chamadores
        existentes; o chatbot usa um prompt de guardrails próprio e resposta curta.
        """
        if not self.base_url or "your_" in self.base_url:
            return {
                "error": "LITELLM_API_URL not configured",
                "ia": self.client_id,
                "success": False,
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            }

        try:
            parsed = None
            attempts = 2  # GRATUIDADE_IA: qwen local pode truncar o JSON a meio;
            # uma 2ª tentativa com a mesma janela resolve a maioria dos casos.
            for attempt in range(attempts):
                async with AI_SEMAPHORE:
                    async with httpx.AsyncClient(timeout=self.timeout) as http:
                        r = await http.post(
                            f"{self.base_url}/v1/chat/completions",
                            headers=self._headers,
                            json={
                                "model": self.model,
                                "messages": [
                                    {"role": "system", "content": system_prompt or SYSTEM_PROMPT},
                                    {"role": "user", "content": prompt},
                                ],
                                "temperature": 0.3,
                                "max_tokens": max_tokens,
                            },
                        )

                    # Let LiteLLM's own fallback handle 429 internally before surfacing
                    if r.status_code == 429:
                        # Include body for debugging — LiteLLM cooldown messages are diagnostic
                        body = r.text[:500] if hasattr(r, "text") else ""
                        logger.warning(f"LiteLLM 429 ({self.client_id}): {body[:200]}")
                        return {
                            "error": f"Rate limit (LiteLLM) {body[:200]}",
                            "ia": self.client_id,
                            "success": False,
                            "usage": {"prompt_tokens": 0, "completion_tokens": 0},
                        }
                    if r.status_code >= 500:
                        body = r.text[:500] if hasattr(r, "text") else ""
                        logger.warning(f"LiteLLM {r.status_code} ({self.client_id}): {body[:200]}")
                        # Don't raise immediately — let caller retry via orchestrator backoff
                        return {
                            "error": f"Server error {r.status_code} (LiteLLM) {body[:200]}",
                            "ia": self.client_id,
                            "success": False,
                            "usage": {"prompt_tokens": 0, "completion_tokens": 0},
                        }

                    r.raise_for_status()
                    data = r.json()
                    raw_text = data["choices"][0]["message"]["content"]

                from .validation import clean_json
                cleaned = clean_json(raw_text)
                try:
                    parsed = json.loads(cleaned)
                    break
                except json.JSONDecodeError as je:
                    logger.warning(
                        f"JSON invalid ({self.client_id}) attempt {attempt+1}/{attempts}: {je} "
                        f"raw[:180]={raw_text[:180]!r}"
                    )
                    if attempt + 1 < attempts:
                        continue
                    raise

            parsed["ia"] = self.client_id
            parsed["success"] = True
            parsed["usage"] = {
                "prompt_tokens": data.get("usage", {}).get("prompt_tokens", 0) or 0,
                "completion_tokens": data.get("usage", {}).get("completion_tokens", 0) or 0,
            }
            return parsed

        except Exception as e:
            logger.error(f"Erro LiteLLM ({self.client_id}): {type(e).__name__}: {e}")
            return {
                "error": str(e),
                "ia": self.client_id,
                "success": False,
                "usage": {"prompt_tokens": 0, "completion_tokens": 0},
            }

    async def summarize(self, prompt: str) -> str:
        """Chamada simplificada para sumarização (news_collector)."""
        if not self.base_url or "your_" in self.base_url:
            return "Configure LITELLM_API_URL para obter resumos com IA."

        try:
            async with AI_SEMAPHORE:
                async with httpx.AsyncClient(timeout=self.timeout) as http:
                    r = await http.post(
                        f"{self.base_url}/v1/chat/completions",
                        headers=self._headers,
                        json={
                            "model": self.model,
                            "messages": [
                                {"role": "system", "content": SYSTEM_PROMPT},
                                {"role": "user", "content": prompt},
                            ],
                            "temperature": 0.3,
                            "max_tokens": 500,
                        },
                    )
                r.raise_for_status()
                data = r.json()
                content = data["choices"][0]["message"]["content"]
                if not content or not content.strip():
                    logger.warning(f"LiteLLM summarize ({self.client_id}): empty content")
                    return "Não foi possível gerar o resumo no momento."
                # Robust JSON extraction — same clean_json used in analyze()
                try:
                    from .validation import clean_json
                    cleaned = clean_json(content)
                    parsed = json.loads(cleaned)
                    if isinstance(parsed, dict) and parsed.get("resumo"):
                        return parsed["resumo"].strip()
                    # clean_json may have returned plain text wrapped — fallback
                    if isinstance(parsed, dict):
                        # try common keys
                        for k in ("resumo", "summary", "text"):
                            if parsed.get(k):
                                return str(parsed[k]).strip()
                    # Parsed JSON but no resumo/summary/text key — do NOT return the raw
                    # JSON; it is not a usable summary.
                    logger.warning(f"LiteLLM summarize ({self.client_id}): no text key in JSON")
                    return "Não foi possível gerar o resumo no momento."
                except Exception:
                    # JSON pode vir truncado (modelos locais em CPU cortam a
                    # geração). Tenta reparo antes de desistir.
                    repaired = _repair_json(content)
                    if repaired:
                        try:
                            parsed = json.loads(repaired)
                            if isinstance(parsed, dict):
                                for k in ("resumo", "summary", "text"):
                                    if parsed.get(k):
                                        return str(parsed[k]).strip()
                        except Exception:
                            pass
                    # If the output looks like (truncated) JSON, do not surface raw/partial
                    # JSON as the summary — treat it as a failure so callers can try another
                    # fallback instead of persisting a corrupted value.
                    stripped = content.strip()
                    looks_like_json = _looks_like_json(stripped)
                    if looks_like_json:
                        logger.warning(f"LiteLLM summarize ({self.client_id}): truncated/invalid JSON — refusing to persist raw")
                        return "Não foi possível gerar o resumo no momento."
                    # Plain text (not JSON) — return it truncated for safety
                    return stripped[:800]
        except httpx.TimeoutException as e:
            logger.error(f"Erro LiteLLM summarize ({self.client_id}) timeout: {e}")
            return "Não foi possível gerar o resumo no momento (timeout)."
        except Exception as e:
            err = str(e).strip() or f"{type(e).__name__}: {e!r}"
            logger.error(f"Erro LiteLLM summarize ({self.client_id}): {err}")
            return "Não foi possível gerar o resumo no momento."

    async def summarize_plain(self, prompt: str) -> str:
        """Fallback para modelos locais (Ollama) que falham no JSON estrito:
        pede o resumo em texto puro e devolve o texto diretamente."""
        if not self.base_url or "your_" in self.base_url:
            return "Configure LITELLM_API_URL para obter resumos com IA."
        plain_prompt = (
            prompt
            + "\n\nATENÇÃO: NÃO use JSON. Responda apenas com o texto do resumo em português, "
              "sem aspas, sem markdown, sem campos adicionais."
        )
        try:
            async with AI_SEMAPHORE:
                async with httpx.AsyncClient(timeout=self.timeout) as http:
                    r = await http.post(
                        f"{self.base_url}/v1/chat/completions",
                        headers=self._headers,
                        json={
                            "model": self.model,
                            "messages": [
                                {"role": "system", "content": SYSTEM_PROMPT},
                                {"role": "user", "content": plain_prompt},
                            ],
                            "temperature": 0.3,
                            "max_tokens": 500,
                        },
                    )
                r.raise_for_status()
                data = r.json()
                content = data["choices"][0]["message"]["content"]
            if not content or not content.strip():
                logger.warning(f"LiteLLM summarize_plain ({self.client_id}): empty content")
                return "Não foi possível gerar o resumo no momento."
            stripped = content.strip()
            if stripped.startswith("{") or stripped.startswith("```"):
                logger.warning(f"LiteLLM summarize_plain ({self.client_id}): modelo insistiu em JSON")
                return "Não foi possível gerar o resumo no momento."
            return stripped[:800]
        except httpx.TimeoutException as e:
            logger.error(f"Erro LiteLLM summarize_plain ({self.client_id}) timeout: {e}")
            return "Não foi possível gerar o resumo no momento (timeout)."
        except Exception as e:
            logger.error(f"Erro LiteLLM summarize_plain ({self.client_id}): {e}")
            return "Não foi possível gerar o resumo no momento."

    async def analyze_for_screener(self, prompt: str) -> Optional[Dict[str, Any]]:
        """Chamada para screener — retorna dict ou None em caso de falha."""
        result = await self.analyze(prompt)
        if result.get("success"):
            return result
        return None


def get_litellm_client(model: str = "groq-primary", client_id: str = "litellm") -> LiteLLMClient:
    """Factory para criar cliente LiteLLM."""
    return LiteLLMClient(model_name=model, client_id=client_id)
