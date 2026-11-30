import logging
from datetime import datetime, timezone
from typing import Dict, Any, List, Optional

logger = logging.getLogger(__name__)

COST_THRESHOLDS = {
    "warning_daily_usd": 0.05,
    "critical_daily_usd": 0.15,
    "warning_prompt_tokens": 5000,
    "critical_prompt_tokens": 10000,
}


def analyze_run(cost_summary: Dict[str, Any], prompt_size_tokens: int) -> Dict[str, Any]:
    issues: List[str] = []
    recommendations: List[str] = []

    total_cost = cost_summary.get("total_cost_usd", 0)
    total_tokens = cost_summary.get("total_tokens", 0)
    by_provider = cost_summary.get("by_provider", {})

    if total_cost > COST_THRESHOLDS["critical_daily_usd"]:
        issues.append(f"Critical: daily cost ${total_cost:.4f} exceeds ${COST_THRESHOLDS['critical_daily_usd']}")
        recommendations.append("Reduce providers or prompt size immediately")
    elif total_cost > COST_THRESHOLDS["warning_daily_usd"]:
        issues.append(f"Warning: daily cost ${total_cost:.4f} exceeds ${COST_THRESHOLDS['warning_daily_usd']}")
        recommendations.append("Consider reducing providers to economy tier")

    if prompt_size_tokens > COST_THRESHOLDS["critical_prompt_tokens"]:
        issues.append(f"Critical: prompt ~{prompt_size_tokens} tokens exceeds {COST_THRESHOLDS['critical_prompt_tokens']}")
        recommendations.append("Trim historical data further; remove low-value fields")
    elif prompt_size_tokens > COST_THRESHOLDS["warning_prompt_tokens"]:
        issues.append(f"Warning: prompt ~{prompt_size_tokens} tokens exceeds {COST_THRESHOLDS['warning_prompt_tokens']}")
        recommendations.append("Consider reducing precision or removing volume data")

    for prov, data in by_provider.items():
        if data.get("calls", 0) > 0 and data.get("cost_usd", 0) < 0.0001:
            continue
        if data.get("cost_usd", 0) > 0.02:
            recommendations.append(
                f"{prov}: ${data['cost_usd']:.4f} per run "
                f"({data['total_tokens']} tokens). "
                f"Consider switching to cheaper model/tier"
            )

    if len(by_provider) >= 4:
        recommendations.append(
            f"Running {len(by_provider)} providers per day. "
            f"Consider alternating provider sets on different days"
        )

    providers_without_usage = [
        p for p, d in by_provider.items()
        if d.get("prompt_tokens", 0) == 0 and d.get("cost_usd", 0) > 0
    ]
    if providers_without_usage:
        recommendations.append(
            f"Providers {providers_without_usage} have no usage metadata — "
            f"costs are estimated. Enable usage tracking for accurate billing"
        )

    return {
        "analyzed_at": datetime.now(timezone.utc).isoformat(),
        "pipeline_id": cost_summary.get("pipeline_id", ""),
        "total_cost_usd": total_cost,
        "total_tokens": total_tokens,
        "prompt_tokens_estimated": prompt_size_tokens,
        "issues": issues,
        "recommendations": recommendations,
        "provider_count": len(by_provider),
    }


def cost_trend_from_history(history: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not history:
        return {"trend": "insufficient_data"}

    costs = [h.get("total_cost_usd", 0) for h in history if h.get("total_cost_usd")]
    if len(costs) < 2:
        return {"trend": "insufficient_data", "avg_cost_usd": sum(costs) / len(costs) if costs else 0}

    avg = sum(costs) / len(costs)
    last = costs[-1]
    trend = "stable"
    if last > avg * 1.3:
        trend = "increasing"
    elif last < avg * 0.7:
        trend = "decreasing"

    return {
        "trend": trend,
        "avg_cost_usd": round(avg, 6),
        "last_cost_usd": round(last, 6),
        "total_runs": len(costs),
        "total_cost_usd": round(sum(costs), 6),
    }
