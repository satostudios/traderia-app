import logging
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

PROMPT_FIELD_WEIGHTS = {
    "current": 1, "open": 1, "high": 1, "low": 1, "change_pct": 1,
    "volume": 1, "change": 1, "prev_close": 0,
}

VOLATILITY_SCORE_WEIGHTS = {
    "annual_pct": 1, "fear_score": 1, "risk_level": 1, "risk_color": 1,
    "atr": 1, "bollinger": 1, "daily_pct": 0, "returns": 0,
}


def trim_market_data(market_data: Dict[str, Any]) -> Dict[str, Any]:
    trimmed = {}
    for mkey, mval in market_data.items():
        if "error" in mval:
            trimmed[mkey] = {"error": mval["error"]}
            continue
        indices = {}
        for ik, iv in mval.get("indices", {}).items():
            if "error" in iv:
                continue
            indices[ik] = {
                k: v for k, v in iv.items()
                if k in PROMPT_FIELD_WEIGHTS and PROMPT_FIELD_WEIGHTS[k] > 0
            }
        trimmed[mkey] = {"name": mval.get("name"), "indices": indices}
    return trimmed


def trim_volatility(vol_data: Dict[str, Any]) -> Dict[str, Any]:
    trimmed = {}
    for mkey, mval in vol_data.items():
        if "error" in mval:
            continue
        vol = mval.get("volatility", {})
        trimmed[mkey] = {
            k: v for k, v in vol.items()
            if k in VOLATILITY_SCORE_WEIGHTS and VOLATILITY_SCORE_WEIGHTS[k] > 0
        }
    return trimmed


def estimate_token_savings(original: Dict, trimmed: Dict) -> dict:
    import json
    orig_size = len(json.dumps(original, ensure_ascii=False))
    trim_size = len(json.dumps(trimmed, ensure_ascii=False))
    saved = orig_size - trim_size
    return {
        "original_chars": orig_size,
        "trimmed_chars": trim_size,
        "saved_chars": saved,
        "saved_tokens_est": saved // 4,
        "reduction_pct": round((saved / orig_size) * 100, 1) if orig_size > 0 else 0,
    }


PROVIDER_TIERS = {
    "economy": ("groq", "gemini", "deepseek"),
    "standard": ("mistral",),
    "premium": ("claude",),
}


def select_providers(budget_usd: float = 0.05) -> list:
    if budget_usd <= 0:
        return list(PROVIDER_TIERS["economy"])
    if budget_usd < 0.03:
        return [PROVIDER_TIERS["economy"][0]]
    if budget_usd < 0.10:
        return PROVIDER_TIERS["economy"]
    return [p for tier in PROVIDER_TIERS.values() for p in tier]


def max_tokens_for_provider(provider: str) -> int:
    sizes = {
        "claude": 2048, "mistral": 2048, "gemini": 2048,
        "groq": 1024, "deepseek": 1024,
    }
    return sizes.get(provider, 2048)
