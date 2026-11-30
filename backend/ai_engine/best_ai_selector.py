"""
Best AI Selector — chooses primary and backup AIs based on historical performance.

Uses get_ai_performance (success rate, avg_score) to rank providers.
Groq is default primary (fast, cheap), but if historical data shows another
provider is more reliable, it will be promoted.

Fallback chain: if primary fails, try next best until success.
"""

import logging
from typing import List, Dict, Tuple, Optional

logger = logging.getLogger(__name__)

# Default ranking when no history exists — Groq primary, then Mistral, Gemini, DeepSeek + Ollama local (free)
DEFAULT_RANKING = [
    "litellm_groq",
    "litellm_mistral",
    "litellm_gemini",
    "litellm_deepseek",
    "litellm_qwen25",
]

# Mapping from performance provider names to orchestrator client ids
# Performance table stores provider as saved (e.g., litellm_groq), so direct match
# But also handle legacy names
PROVIDER_ALIASES = {
    "groq": "litellm_groq",
    "mistral": "litellm_mistral",
    "gemini": "litellm_gemini",
    "deepseek": "litellm_deepseek",
    "openrouter": "litellm_auto",
    "auto": "litellm_auto",
    "nemotron": "litellm_nemotron",
    "oxalpha": "litellm_auto",
    "llama32": "litellm_qwen25",
    "phi4mini": "litellm_phi4mini",
    "qwen25": "litellm_qwen25",
    "olama": "litellm_qwen25",
    "ollama": "litellm_qwen25",
}


def _normalize_provider(p: str) -> str:
    p = p.lower()
    return PROVIDER_ALIASES.get(p, p)


async def get_ranked_models(days: int = 30) -> List[str]:
    """
    Return ordered list of provider ids ranked by historical performance.
    Tries to query DB; falls back to DEFAULT_RANKING if DB empty or unavailable.
    Ranking: success_pct desc, avg_score desc, total_calls desc
    """
    try:
        from backend.db.postgres import get_ai_performance
        perf = await get_ai_performance(days=days)
        if not perf:
            logger.info("BestAI: no history, using default ranking")
            return DEFAULT_RANKING.copy()

        # Sort by success_pct, avg_score, successful
        ranked = sorted(
            perf,
            key=lambda x: (x.get("success_pct", 0), x.get("avg_score", 0), x.get("successful", 0)),
            reverse=True,
        )
        # Extract provider names that are in our known models
        known = set(DEFAULT_RANKING)
        ordered = []
        for p in ranked:
            prov = _normalize_provider(p["provider"])
            if prov in known and prov not in ordered:
                ordered.append(prov)
        # Append any missing from default
        for prov in DEFAULT_RANKING:
            if prov not in ordered:
                ordered.append(prov)

        logger.info(f"BestAI ranking (30d): {ordered} from {len(perf)} providers")
        return ordered

    except Exception as e:
        logger.warning(f"BestAI: failed to get performance ranking: {e} — using default")
        return DEFAULT_RANKING.copy()


def get_fallback_chain(primary: str, ranked: List[str] | None = None) -> List[str]:
    """
    Given primary model, return fallback chain in ranking order excluding primary.
    """
    if ranked is None:
        ranked = DEFAULT_RANKING
    return [m for m in ranked if m != primary]


async def try_with_fallback(
    prompt: str,
    primary_model: str = "groq-primary",
    primary_id: str = "litellm_groq",
    max_tries: int = 3,
) -> Tuple[Optional[Dict], str]:
    """
    Try primary model, then fallbacks in ranking order until success.
    Returns (result_dict, successful_provider_id) or (None, "")
    """
    from .litellm_client import LiteLLMClient

    ranked = await get_ranked_models()
    # Ensure primary is first
    if primary_id in ranked:
        ranked.remove(primary_id)
    ranked = [primary_id] + ranked

    # Map client_id to model_name
    model_map = {
        "litellm_groq": "groq-primary",
        "litellm_mistral": "mistral-primary",
        "litellm_gemini": "gemini-primary",
        "litellm_nemotron": "openrouter-nemotron-ultra",
        "litellm_auto": "openrouter-auto",
        "litellm_deepseek": "deepseek-primary",
        "litellm_qwen25": "ollama-qwen25",
        "litellm_phi4mini": "ollama-phi4mini",
        "litellm_llama32": "ollama-llama32",
    }

    for provider_id in ranked[:max_tries]:
        model = model_map.get(provider_id, primary_model)
        client = LiteLLMClient(model_name=model, client_id=provider_id)
        try:
            result = await client.analyze(prompt)
            if result and result.get("success"):
                logger.info(f"BestAI: {provider_id} succeeded (fallback chain, primary was {primary_id})")
                return result, provider_id
            else:
                logger.warning(f"BestAI: {provider_id} failed: {result.get('error','')[:100]} — trying next")
        except Exception as e:
            logger.warning(f"BestAI: {provider_id} exception: {e} — trying next")
            continue

    return None, ""


def select_best_resume(candidates: List[str], primary_idx: int = 0) -> str:
    """
    Select best resume from consensus candidates.
    Prefers primary (Groq) if valid, else longest/detailed.
    """
    valid = [c for c in candidates if c and "Não foi possível" not in c and len(c.strip()) > 20]
    if not valid:
        return "Não foi possível gerar o resumo no momento."

    # Prefer primary if it succeeded
    if primary_idx < len(candidates) and candidates[primary_idx] and candidates[primary_idx] in valid:
        return candidates[primary_idx]

    # Else longest (heuristic for detail)
    return max(valid, key=len)
