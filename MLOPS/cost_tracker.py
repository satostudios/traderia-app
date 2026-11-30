import logging
from datetime import datetime, timezone
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# Canonical pricing keys — match orchestrator LITELLM_MODELS + screener models + legacy direct clients
# Aliases (litellm_*, screener_*, or_*) are normalized at lookup time
PROVIDER_PRICING: Dict[str, Dict[str, Any]] = {
    "claude": {
        "model": "claude-sonnet-4-20250514",
        "input_per_mtok": 3.0,
        "output_per_mtok": 15.0,
        "currency": "USD",
    },
    "mistral": {
        "model": "mistral-small-latest",
        "input_per_mtok": 0.10,
        "output_per_mtok": 0.30,
        "currency": "USD",
        "note": "Free tier: 1B tokens/month (no card)",
    },
    "gemini": {
        "model": "gemini-2.5-flash",
        "input_per_mtok": 0.075,
        "output_per_mtok": 0.30,
        "currency": "USD",
        "note": "Free tier: ~1500 req/day (no card)",
    },
    "groq": {
        "model": "openai/gpt-oss-120b",
        "input_per_mtok": 0.15,
        "output_per_mtok": 0.60,
        "currency": "USD",
        "note": "Replaced llama-3.3-70b-versatile (deprecated)",
    },
    "deepseek": {
        "model": "deepseek-v3.2",
        "input_per_mtok": 0.28,
        "output_per_mtok": 0.42,
        "currency": "USD",
        "note": "Free tier: 5M tokens (one-time)",
    },
    "openrouter": {
        "model": "auto",
        "input_per_mtok": 1.0,
        "output_per_mtok": 4.0,
        "currency": "USD",
        "note": "OpenRouter auto-router — model varies; using fallback pricing",
    },
    # Explicit LiteLLM gateway aliases — same pricing as underlying provider
    "litellm_groq": {
        "model": "openai/gpt-oss-120b",
        "input_per_mtok": 0.15,
        "output_per_mtok": 0.60,
        "currency": "USD",
    },
    "litellm_mistral": {
        "model": "mistral-small-latest",
        "input_per_mtok": 0.10,
        "output_per_mtok": 0.30,
        "currency": "USD",
    },
    "litellm_gemini": {
        "model": "gemini-2.5-flash",
        "input_per_mtok": 0.075,
        "output_per_mtok": 0.30,
        "currency": "USD",
    },
    "litellm_nemotron": {
        "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "input_per_mtok": 0.0,
        "output_per_mtok": 0.0,
        "currency": "USD",
    },
    "litellm_auto": {
        "model": "auto",
        "input_per_mtok": 1.0,
        "output_per_mtok": 4.0,
        "currency": "USD",
        "note": "OpenRouter auto-router — cost varies by selected model",
    },"litellm_deepseek": {
        "model": "deepseek-v3.2",
        "input_per_mtok": 0.28,
        "output_per_mtok": 0.42,
        "currency": "USD",
    },
    # Screener-specific LiteLLM ids
    "screener_groq": {
        "model": "openai/gpt-oss-120b",
        "input_per_mtok": 0.15,
        "output_per_mtok": 0.60,
        "currency": "USD",
    },
    "screener_mistral": {
        "model": "mistral-small-latest",
        "input_per_mtok": 0.10,
        "output_per_mtok": 0.30,
        "currency": "USD",
    },
    "screener_gemini": {
        "model": "gemini-2.5-flash",
        "input_per_mtok": 0.075,
        "output_per_mtok": 0.30,
        "currency": "USD",
    },
    "screener_nemotron": {
        "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "input_per_mtok": 0.0,
        "output_per_mtok": 0.0,
        "currency": "USD",
    },
    "screener_auto": {
        "model": "auto",
        "input_per_mtok": 1.0,
        "output_per_mtok": 4.0,
        "currency": "USD",
        "note": "OpenRouter auto-router — cost varies by selected model",
    },
    "news_summary": {
        "model": "openai/gpt-oss-120b",
        "input_per_mtok": 0.15,
        "output_per_mtok": 0.60,
        "currency": "USD",
    },
    # Modelo local no Ollama (container opencode): sem custo por token
    "qwen_direct": {
        "model": "qwen2.5:3b (local)",
        "input_per_mtok": 0.0,
        "output_per_mtok": 0.0,
        "currency": "USD",
    },
}

DEFAULT_FALLBACK_PRICING = {
    "input_per_mtok": 1.0,
    "output_per_mtok": 4.0,
    "currency": "USD",
    "note": "Unknown provider — using fallback pricing",
}


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def _normalize_provider(provider: str) -> str:
    """Map gateway ids (litellm_*, screener_*, or_*) to canonical keys."""
    if provider in PROVIDER_PRICING:
        return provider
    # Strip common prefixes
    lower = provider.lower()
    for prefix in ("litellm_", "screener_", "or_"):
        if lower.startswith(prefix):
            # Try stripping prefix and also mapping via known aliases
            stripped = lower[len(prefix):]
            # litellm_groq -> groq, screener_nemotron -> litellm_nemotron alias exists above, so first check full
            # fallback to stripped canonical
            if stripped in PROVIDER_PRICING:
                return stripped
            # Handle nemotron/auto/oxalpha shorthand
            if "nemotron" in stripped:
                return "litellm_nemotron" if provider.startswith("litellm") or provider.startswith("screener") else "openrouter"
            if stripped == "auto" or "oxalpha" in stripped or "ox_alpha" in stripped:
                return "litellm_auto" if provider.startswith("litellm") or provider.startswith("screener") else "openrouter"
    # Try fuzzy: if provider contains known canonical substring
    for canon in ("groq", "mistral", "gemini", "claude", "deepseek", "nemotron", "auto", "oxalpha"):
        if canon in lower:
            if canon == "nemotron":
                return "litellm_nemotron"
            if canon == "auto" or canon == "oxalpha":
                return "litellm_auto"
            return canon
    return provider


def cost_for_tokens(provider: str, prompt_tokens: int, completion_tokens: int) -> Dict[str, Any]:
    norm = _normalize_provider(provider)
    pricing = PROVIDER_PRICING.get(norm, PROVIDER_PRICING.get(provider, DEFAULT_FALLBACK_PRICING))

    input_cost = (prompt_tokens / 1_000_000) * pricing["input_per_mtok"]
    output_cost = (completion_tokens / 1_000_000) * pricing["output_per_mtok"]

    return {
        "provider": provider,
        "model": pricing.get("model", provider),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "input_cost_usd": round(input_cost, 8),
        "output_cost_usd": round(output_cost, 8),
        "cost_usd": round(input_cost + output_cost, 8),
        "currency": pricing.get("currency", "USD"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


def format_cost_line(cost: Dict[str, Any]) -> str:
    tokens = cost["total_tokens"]
    usd = cost["cost_usd"]
    return (
        f"{cost['provider']:>12}  {cost['model']:>30}  "
        f"prompt={cost['prompt_tokens']:<6}  "
        f"completion={cost['completion_tokens']:<6}  "
        f"total={tokens:<6}  "
        f"${usd:.6f}"
    )


class CostLedger:
    def __init__(self, pipeline_id: str = ""):
        self.pipeline_id = pipeline_id
        self.entries: list = []
        self.prompt_size_estimate: int = 0

    def set_prompt_size(self, prompt: str):
        self.prompt_size_estimate = estimate_tokens(prompt)

    def add(self, provider: str, prompt_tokens: int, completion_tokens: int) -> Dict[str, Any]:
        entry = cost_for_tokens(provider, prompt_tokens, completion_tokens)
        self.entries.append(entry)
        logger.info(f"[COST] {format_cost_line(entry)}")
        return entry

    def add_from_response(self, provider: str, response: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        usage = response.get("usage", {})
        if not usage or not usage.get("prompt_tokens"):
            logger.warning(f"[COST] No usage data for {provider} — estimating from prompt")
            prompt_tok = self.prompt_size_estimate
            completion_tok = usage.get("completion_tokens", 0) or 500
            return self.add(provider, prompt_tok, completion_tok)
        return self.add(
            provider,
            usage["prompt_tokens"],
            usage.get("completion_tokens", 0) or 0,
        )

    def summary(self) -> Dict[str, Any]:
        if not self.entries:
            return {
                "pipeline_id": self.pipeline_id,
                "total_cost_usd": 0.0,
                "total_tokens": 0,
                "total_calls": 0,
                "by_provider": {},
            }

        total_cost = sum(e["cost_usd"] for e in self.entries)
        total_tokens = sum(e["total_tokens"] for e in self.entries)
        by_provider: Dict[str, Any] = {}

        for e in self.entries:
            p = e["provider"]
            if p not in by_provider:
                by_provider[p] = {
                    "calls": 0, "model": e["model"],
                    "prompt_tokens": 0, "completion_tokens": 0,
                    "total_tokens": 0, "cost_usd": 0.0,
                }
            by_provider[p]["calls"] += 1
            by_provider[p]["prompt_tokens"] += e["prompt_tokens"]
            by_provider[p]["completion_tokens"] += e["completion_tokens"]
            by_provider[p]["total_tokens"] += e["total_tokens"]
            by_provider[p]["cost_usd"] += e["cost_usd"]
            by_provider[p]["cost_usd"] = round(by_provider[p]["cost_usd"], 6)

        return {
            "pipeline_id": self.pipeline_id,
            "total_cost_usd": round(total_cost, 6),
            "total_tokens": total_tokens,
            "total_calls": len(self.entries),
            "by_provider": by_provider,
        }

    def log_summary(self):
        s = self.summary()
        logger.info("=" * 70)
        logger.info(f"[COST] Pipeline {s['pipeline_id']} — Summary")
        logger.info(f"[COST] Total: ${s['total_cost_usd']:.6f}  |  Tokens: {s['total_tokens']}  |  Calls: {s['total_calls']}")
        if s["by_provider"]:
            logger.info(f"{'Provider':>12}  {'Model':>30}  {'Calls':>5}  {'Prompt Tok':>10}  {'Comp Tok':>10}  {'Total Tok':>10}  {'Cost $':>12}")
            for prov, data in sorted(s["by_provider"].items()):
                logger.info(
                    f"{prov:>12}  {data['model']:>30}  {data['calls']:>5}  "
                    f"{data['prompt_tokens']:>10}  {data['completion_tokens']:>10}  "
                    f"{data['total_tokens']:>10}  ${data['cost_usd']:<10.6f}"
                )
        logger.info("=" * 70)
