"""
Orquestrador Multi-IA com controle de concorrência e Retry Exponencial.

Suporta dois modos:
1. LiteLLM Gateway (recomendado) — clientes unificados via gateway
2. Legacy — clientes individuais por provider (backward compatibility)

O gateway é detectado automaticamente via LITELLM_API_URL.
"""

import asyncio
import json
import logging
import httpx
from typing import Dict, Any, List
from datetime import datetime, UTC

from .aggregator       import ResponseAggregator, MARKETS as AI_MARKETS, EXTRA_MARKETS, ALL_MARKETS
from .validation       import validate_analysis_response
from backend.config    import settings
from MLOPS.cost_tracker  import CostLedger
from MLOPS.improvements  import analyze_run

logger = logging.getLogger(__name__)

# Fallback synthetic resume when all AIs fail — ensures frontend never gets empty
FALLBACK_SYNTHETIC_TEMPLATE = """Mercados analisados em {date}: {markets_summary}. Volatilidade global: {volatility}. Dados insuficientes para análise completa de IA — resumo sintético gerado a partir de indicadores técnicos."""

ANALYSIS_PROMPT = """\
Você é um analista financeiro quantitativo sênior especializado em mercados globais.

## Dados de Mercado (hoje)
{market_data}

## Métricas de Volatilidade (hoje)
{volatility_data}

## Regras:
- Baseie-se APENAS nos dados fornecidos. Sem extrapolações.
- Sentimento por mercado deve refletir change_pct e fear_score do dia.
- Use linguagem calibrada: prefira "melhor desempenho relativo" a "otimismo", "pressão cambial" a "pessimismo".
- fear_score > 70 → classifique volatilidade como "alta" ou "muito_alta", nunca "moderada".
- Recomendações devem vir dos sinais técnicos (change_pct, fear_score, bollinger, atr).
- score_confiança reflete qualidade dos dados, não otimismo.
- Bollinger %B > 0.95 → sobrecomprado (cautela em LONG). %B < 0.05 → sobrevendido (oportunidade LONG).
- Bollinger bandwidth < 2% → compressão (movimento iminente em 1-3 dias). bandwidth > 5% → alta volatilidade.

## Output (JSON válido, sem markdown)
{{
  "sentimento_geral": "otimista|neutro|pessimista",
  "score_confianca": 0-100,
  "mercados": {{
    "brasil":    {{"sentimento": "otimista|neutro|pessimista", "score": 0-100, "resumo": "1 frase", "oportunidades": ["..."], "riscos": ["..."]}},
    "eua":       {{"sentimento": "...", "score": 0-100, "resumo": "...", "oportunidades": [...], "riscos": [...]}},
    "alemanha":  {{mesma estrutura}},
    "inglaterra":{{mesma estrutura}},
    "japao":     {{mesma estrutura}},
    "turquia":   {{mesma estrutura}}
  }},
  "volatilidade_global": {{"nivel": "baixo|moderado|alto|muito_alto", "resumo": "1 frase calibrada"}},
  "recomendacoes_top3": [{{"tipo": "compra|venda|aguardar", "ativo": "ticker", "mercado": "país", "motivo": "técnico"}}],
  "riscos_globais": [{{"risco": "descrição", "probabilidade": "baixa|media|alta", "impacto": "baixo|medio|alto"}}],
  "resumo_executivo": "2-3 frases calibradas sobre o que os dados mostram hoje"
}}
"""

# Segunda rodada: os 6 mercados extras, num prompt do mesmo tamanho do principal
# (o modelo local em CPU não termina um prompt com os 12 de uma vez).
EXTRA_ANALYSIS_PROMPT = """\
Você é um analista financeiro quantitativo sênior especializado em mercados globais.

## Dados de Mercado (hoje)
{market_data}

## Métricas de Volatilidade (hoje)
{volatility_data}

## Regras:
- Baseie-se APENAS nos dados fornecidos. Sem extrapolações.
- Sentimento por mercado deve refletir change_pct e fear_score do dia.
- Use linguagem calibrada: prefira "melhor desempenho relativo" a "otimismo", "pressão cambial" a "pessimismo".
- fear_score > 70 → cite volatilidade alta nos riscos.
- Bollinger %B > 0.95 → sobrecomprado. %B < 0.05 → sobrevendido. bandwidth < 2% → compressão.
- score_confiança reflete qualidade dos dados, não otimismo.

## Output (JSON válido, sem markdown)
{{
  "score_confianca": 0-100,
  "mercados": {{
    "franca":    {{"sentimento": "otimista|neutro|pessimista", "score": 0-100, "resumo": "1 frase", "oportunidades": ["..."], "riscos": ["..."]}},
    "hongkong":  {{mesma estrutura}},
    "india":     {{mesma estrutura}},
    "canada":    {{mesma estrutura}},
    "coreia":    {{mesma estrutura}},
    "australia": {{mesma estrutura}}
  }}
}}
"""

# LiteLLM model names configured in litellm/config.yaml
# Branch GRATUIDADE_IA: OpenRouter removido como consenso (402 sem créditos);
# entra DeepSeek free tier + modelo local gratuito via container `opencode` (Ollama).
# phi4-mini/qwen2.5 ficam como fallback GATEWAY (litellm config), fora do consenso ativo.
LITELLM_MODELS = [
    ("litellm_groq", "groq-primary"),
    ("litellm_mistral", "mistral-primary"),
    ("litellm_gemini", "gemini-primary"),
    ("litellm_deepseek", "deepseek-primary"),
]


class AIOrchestrator:
    def __init__(self):
        self.use_litellm = bool(settings.litellm_api_url)
        self.clients = {}

        if self.use_litellm:
            logger.info("Orchestrator: using LiteLLM gateway at %s", settings.litellm_api_url)
            from .litellm_client import LiteLLMClient, gateway_model_configured
            for client_id, model_name in LITELLM_MODELS:
                if gateway_model_configured(model_name):   # sem chave no .env só daria erro
                    self.clients[client_id] = LiteLLMClient(model_name=model_name, client_id=client_id)
        else:
            logger.info("Orchestrator: using legacy clients (no LiteLLM configured)")
            from .claude_client    import ClaudeClient
            from .mistral_client   import MistralClient
            from .gemini_client    import GeminiClient
            from .groq_client      import GroqClient
            from .deepseek_client  import DeepSeekClient
            from .openrouter_client import OpenRouterClient
            from .opencode_client  import OpenCodeClient

            self.clients = {
                "claude":   ClaudeClient(),
                "mistral":  MistralClient(),
                "gemini":   GeminiClient(),
                "groq":     GroqClient(),
                "deepseek": DeepSeekClient(),
            }
            if settings.opencode_api_url:
                self.clients["opencode"] = OpenCodeClient()
            for client_id, model_name in settings.openrouter_model_list:
                self.clients[client_id] = OpenRouterClient(model_name=model_name, client_id=client_id)

        self.aggregator = ResponseAggregator()
        self.semaphore = asyncio.Semaphore(3)

    async def analyze_markets(self, market_data: Dict, volatility_data: Dict) -> Dict:
        # Strip error entries and history arrays to keep prompt small
        # (GRATUIDADE_IA: prompt enxuto = o modelo local em CPU responde em
        # minutos em vez de 15min+; qwen2.5:3b a 5373 chars não terminava nem
        # em 900s. Só current+change_pct são usados nas regras de sentimento.)
        def _clean_market(data: Dict) -> Dict:
            if "error" in data:
                return {"error": data["error"]}
            indices = {}
            for k, v in data.get("indices", {}).items():
                if "error" not in v:
                    indices[k] = {f: v[f] for f in ("current", "change_pct") if f in v}
            return {"name": data.get("name"), "indices": indices}

        # Duas rodadas com prompts do mesmo tamanho: os 6 mercados principais e,
        # depois, os 6 extras. Um prompt único com os 12 não termina no modelo local.
        def _build_prompt(template: str, markets) -> str:
            clean_market = {k: _clean_market(v) for k, v in market_data.items() if k in markets}
            clean_vol = {
                k: v.get("volatility", {})
                for k, v in volatility_data.items()
                if "error" not in v and k in markets
            }
            return template.format(
                market_data=json.dumps(clean_market, ensure_ascii=False, separators=(",", ":")),
                volatility_data=json.dumps(clean_vol, ensure_ascii=False, separators=(",", ":")),
            )

        prompt = _build_prompt(ANALYSIS_PROMPT, AI_MARKETS)

        ledger = CostLedger()
        ledger.set_prompt_size(prompt)

        # Get ranked models for best AI selection (historical performance weighting)
        try:
            from .best_ai_selector import get_ranked_models
            ranked = await get_ranked_models(days=30)
            # Reorder task_map by ranking so best AI is tried first and weighted higher
            # Keep all clients but log ranking
            logger.info(f"Orchestrator ranking: {ranked}")
        except Exception as e:
            ranked = list(self.clients.keys())
            logger.warning(f"Orchestrator ranking fallback: {e}")

        # "Minhas IAs": IAs que o usuário cadastrou no painel com a própria chave
        from .user_providers import load_enabled_clients
        user_clients = await load_enabled_clients()
        if user_clients:
            logger.info(f"Orchestrator: + {len(user_clients)} IA(s) do usuário: {list(user_clients)}")
        clients = {**self.clients, **user_clients}


        # GRATUIDADE_IA: caminho DIRETO ao Ollama (sem proxy LiteLLM) como membro
        # extra do consenso. O proxy aplica timeout ~60s na rota ollama sob carga e
        # corta o JSON no meio (truncamento → "all AIs failed" → consenso sintético).
        # A chamada direta /api/chat com format=json completa o prompt de 6 mercados.
        async def _call_qwen_direct(prompt: str) -> Dict[str, Any]:
            from .litellm_client import SYSTEM_PROMPT as _ORCH_SYSTEM_PROMPT
            from .validation import clean_json
            raw = ""
            try:
                async with self.semaphore:
                    # Timeout DEVE ser menor que a janela do consenso do orchestrator (900s)
                    # para não virar trabalho fantasma. 860s = 900s - 40s de folga.
                    async with httpx.AsyncClient(timeout=860) as http:
                        r = await http.post(
                            "http://opencode:11434/api/chat",
                            json={
                                "model": "qwen2.5:3b",
                                "messages": [
                                    {"role": "system", "content": _ORCH_SYSTEM_PROMPT},
                                    {"role": "user", "content": prompt},
                                ],
                                "stream": False,
                                "format": "json",
                                "options": {"temperature": 0.3, "num_predict": 4096},
                            },
                        )
                        r.raise_for_status()
                        data = r.json()
                        raw = data.get("message", {}).get("content", "")
                parsed = json.loads(clean_json(raw))
                if isinstance(parsed, dict) and parsed:
                    parsed["ia"] = "qwen_direct"
                    parsed["success"] = True
                    prompt_usage = data.get("prompt_eval_count") or 0
                    parsed["usage"] = {"prompt_tokens": prompt_usage, "completion_tokens": data.get("eval_count") or 0}
                    return parsed
            except Exception as e:
                logger.warning(f"Orchestrator qwen_direct failed: {type(e).__name__}: {e} (prompt={len(prompt)}ch raw={raw[:160]!r})")
            return {"error": "qwen_direct failed", "ia": "qwen_direct", "success": False, "usage": {"prompt_tokens": 0, "completion_tokens": 0}}

        async def _run_round(round_prompt: str) -> Dict[str, Any]:
            task_map = {
                name: asyncio.create_task(self._analyze_with_retry(name, client, round_prompt))
                for name, client in clients.items()
            }
            task_map["qwen_direct"] = asyncio.create_task(_call_qwen_direct(round_prompt))
            return await self._collect_round(task_map)

        ai_responses = await _run_round(prompt)

        # Segunda rodada: mercados extras. As respostas entram no "mercados" de cada IA.
        if any(k in market_data for k in EXTRA_MARKETS):
            try:
                from .litellm_client import await_ollama_idle
                await await_ollama_idle()
            except Exception:
                pass
            extra_responses = await _run_round(_build_prompt(EXTRA_ANALYSIS_PROMPT, EXTRA_MARKETS))
            merged = 0
            for name, extra in extra_responses.items():
                if not extra.get("success"):
                    continue
                if extra.get("usage", {}).get("prompt_tokens"):
                    ledger.add_from_response(f"{name}_extras", extra)
                base = ai_responses.get(name)
                if base and base.get("success"):
                    novos = {k: v for k, v in (extra.get("mercados") or {}).items()
                             if k in EXTRA_MARKETS and isinstance(v, dict)}
                    base.setdefault("mercados", {}).update(novos)
                    merged += len(novos)
            logger.info(f"Orchestrator: rodada dos mercados extras — {merged} análises de mercado incorporadas")

        for name, resp in ai_responses.items():
            if not resp.get("success"):
                # Chamada que falhou (429/402/timeout) não consumiu tokens cobráveis
                logger.info(f"[COST] {name}: call failed — no cost recorded")
                continue
            if resp.get("usage", {}).get("prompt_tokens"):
                ledger.add_from_response(name, resp)
            else:
                logger.warning(f"[COST] {name}: no usage data — using estimate")
                ledger.add_from_response(name, {"usage": {}})

        # Apply historical weighting: boost best performers
        try:
            from .best_ai_selector import get_ranked_models as _gr
            # Build weight multiplier from ranking (first gets 1.5x, second 1.2x, rest 1.0)
            # This is applied post-hoc by adjusting score_confianca before aggregation
            for idx, prov in enumerate(ranked):
                if prov in ai_responses and ai_responses[prov].get("success"):
                    boost = 1.5 if idx == 0 else 1.2 if idx == 1 else 1.0
                    orig = ai_responses[prov].get("score_confianca", 50)
                    ai_responses[prov]["score_confianca"] = min(100, int(orig * boost))
                    if boost != 1.0:
                        logger.info(f"BestAI boost: {prov} score {orig} -> {ai_responses[prov]['score_confianca']} (rank {idx})")
        except Exception as e:
            logger.debug(f"BestAI weighting failed: {e}")

        consensus = self.aggregator.aggregate(ai_responses)
        # Nome que o usuário deu às IAs de "Minhas IAs" (a tela mostra no lugar do código interno)
        nomes = {k: v["ia_nome"] for k, v in ai_responses.items() if isinstance(v, dict) and v.get("ia_nome")}
        if nomes and isinstance(consensus, dict) and "error" not in consensus:
            consensus["ias_nomes"] = nomes

        # If all AIs failed, generate synthetic fallback resume to ensure frontend never empty
        if "error" in consensus:
            logger.warning("Orchestrator: all AIs failed, generating synthetic fallback consensus")
            consensus = self._generate_synthetic_consensus(market_data, volatility_data, ai_responses)
            # Mark that this is synthetic
            consensus["is_synthetic"] = True
            consensus["synthetic_reason"] = "All AIs failed — fallback generated from market data"
        else:
            # GRATUIDADE_IA: quando as APIs estão 429/402 e o modelo local (Ollama
            # em CPU) entrega o prompt de 6 mercados com cobertura parcial (3B não
            # gera os 6), o aggregator deixa resumo vazio para os mercados não
            # cobertos. Completa com entrada sintética (dados reais) → nenhum
            # mercado fica sem análise no dashboard.
            if isinstance(consensus.get("mercados"), dict):
                synth = self._generate_synthetic_consensus(market_data, volatility_data, ai_responses).get("mercados", {})
                for mk, entry in consensus["mercados"].items():
                    if not (entry.get("resumo") or entry.get("oportunidades") or entry.get("riscos")):
                        logger.warning(f"Orchestrator: mercado {mk} sem análise IA — preenchendo com síntese de dados")
                        consensus["mercados"][mk] = synth.get(mk, entry)
                consensus["partial_synthetic_merge"] = True

            # Add best AI selection info
            try:
                best_ai = max(
                    [(k, v) for k, v in ai_responses.items() if v.get("success")],
                    key=lambda x: x[1].get("score_confianca", 0),
                )[0] if any(v.get("success") for v in ai_responses.values()) else ranked[0] if ranked else "litellm_groq"
                consensus["best_ai"] = best_ai
                consensus["best_ai_ranking"] = ranked
            except Exception:
                pass

        cost_summary = ledger.summary()
        ledger.log_summary()

        improvements = analyze_run(cost_summary, ledger.prompt_size_estimate)

        return {
            "individual_analyses": ai_responses,
            "consensus": consensus,
            "costs": cost_summary,
            "improvements": improvements,
        }

    async def _collect_round(self, task_map: Dict[str, Any]) -> Dict[str, Any]:
        """Espera as IAs de uma rodada (até 900s), sem cancelar as que ficarem para trás."""
        # Bounded wait (900s — Ollama local em CPU leva 300s+ com o prompt grande
        # de 6 mercados; janela < tempo de geração ⇒ todas as IAs "falham" e o
        # consenso vira sintético) collecting every result as it arrives.
        # NEVER cancel in-flight tasks: aborting makes the Ollama server keep
        # processing the request (phantom backlog) → timeouts in mass. Leftovers
        # finish on their own within their own httpx timeout.
        pending = set(task_map.values())
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 900
        task_by_id = {id(t): name for name, t in task_map.items()}
        ai_responses = {}
        while pending:
            remaining = deadline - loop.time()
            if remaining <= 0:
                break
            done, pending = await asyncio.wait(pending, timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
            for t in done:
                name = task_by_id[id(t)]
                try:
                    ai_responses[name] = t.result()
                except Exception:
                    ai_responses[name] = {"error": "exception", "ia": name, "success": False}
        for name, _t in task_map.items():
            ai_responses.setdefault(name, {"error": "timeout", "ia": name, "success": False})
        return ai_responses

    def _generate_synthetic_consensus(self, market_data: Dict, volatility_data: Dict, ai_responses: Dict) -> Dict:
        """Fallback when all AIs fail — generate basic consensus from market data alone."""
        from datetime import datetime

        # Build simple market summaries from raw data
        mercados = {}
        for market_key in ALL_MARKETS:
            # extras sem dados ficam de fora; os principais mantêm "Dados indisponíveis"
            if market_key in EXTRA_MARKETS and market_key not in market_data:
                continue
            mdata = market_data.get(market_key, {})
            vdata = volatility_data.get(market_key, {}).get("volatility", {})
            indices = mdata.get("indices", {})

            # Determine sentiment from change_pct
            change = None
            for idx_data in indices.values():
                if isinstance(idx_data, dict) and "change_pct" in idx_data:
                    change = idx_data["change_pct"]
                    break

            if change is None:
                sentimento = "neutro"
                resumo = "Dados indisponíveis"
                score = 50
            elif change > 1.0:
                sentimento = "otimista"
                resumo = f"Alta de {change:.2f}% no principal índice"
                score = 70
            elif change < -1.0:
                sentimento = "pessimista"
                resumo = f"Queda de {change:.2f}%"
                score = 70
            else:
                sentimento = "neutro"
                resumo = f"Variação de {change:.2f}% — lateral"
                score = 60

            mercados[market_key] = {
                "sentimento": sentimento,
                "score": score,
                "resumo": resumo,
                "oportunidades": [],
                "riscos": [],
            }

        # Global sentiment from average
        sentiments = [m["sentimento"] for m in mercados.values()]
        if sentiments.count("otimista") > len(sentiments) / 2:
            geral = "otimista"
        elif sentiments.count("pessimista") > len(sentiments) / 2:
            geral = "pessimista"
        else:
            geral = "neutro"

        return {
            "sentimento_geral": geral,
            "score_confianca": 60,
            "mercados": mercados,
            "volatilidade_global": {"nivel": "moderado", "resumo": "Análise sintética — sem IA"},
            "recomendacoes_top3": [],
            "riscos_globais": [],
            "resumo_executivo": f"Análise sintética gerada em {datetime.now().strftime('%d/%m/%Y')}: {geral.upper()} predominante. Dados de volatilidade indicam mercado moderado. IA indisponível — consenso baseado em indicadores técnicos diretos.",
            "ia_agreement_pct": 0.0,
            "ias_disponiveis": [],
            "ias_com_erro": list(ai_responses.keys()),
        }

    async def _analyze_with_retry(self, name: str, client: Any, prompt: str, retries: int = 1) -> Dict:
        """Executa a análise com semáforo e retry curto em caso de Rate Limit, JSON inválido ou timeout."""
        backoff = 10
        last_result: Dict = {"error": "Max retries exceeded", "ia": name, "success": False}

        for attempt in range(retries):
            result = None
            async with self.semaphore:
                result = await client.analyze(prompt)
                last_result = result

            if not result.get("success"):
                error_str = str(result.get("error", ""))
                is_rate_limit = "429" in error_str or "Rate limit" in error_str
                is_json_error = (
                    "JSONDecodeError" in error_str
                    or "json" in error_str.lower()
                    or "Expecting value" in error_str
                    or "Unterminated string" in error_str
                )
                is_timeout = (
                    "timeout" in error_str.lower()
                    or "timed out" in error_str.lower()
                    or "ReadTimeout" in error_str
                    or "ConnectTimeout" in error_str
                )
                is_server_error = (
                    "500" in error_str
                    or "502" in error_str
                    or "503" in error_str
                    or "Server error" in error_str
                    or "Internal Server Error" in error_str
                )

                if is_rate_limit or is_json_error or is_timeout or is_server_error:
                    kind = "Rate Limit" if is_rate_limit else "JSON error" if is_json_error else "Timeout" if is_timeout else "Server error"
                    logger.warning(
                        f"IA {name}: {kind}. "
                        f"Tentativa {attempt + 1}/{retries}. Aguardando {backoff}s... err={error_str[:200]}"
                    )
                    await asyncio.sleep(backoff)
                    backoff *= 2
                    continue

                # Erros não-retriáveis (API key ausente, 401, 402 Payment Required, etc.) — falha imediata
                return result

            validated = validate_analysis_response(result)
            result.update(validated)
            return result

        logger.error(f"IA {name}: todas as {retries} tentativas falharam.")
        return last_result
