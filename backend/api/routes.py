"""
Endpoints REST da plataforma Traderia.
Expondo dados de mercado, análise de volatilidade e consenso IA.
"""

from fastapi import APIRouter, HTTPException, Query, Request
from slowapi import Limiter
from slowapi.util import get_remote_address
from typing import Optional, List, Dict, Any
from datetime import datetime
import pytz
from pydantic import BaseModel, Field, field_validator

from backend.ai_engine import user_providers as up
from backend.db.redis_client import get_cached_report
from backend.db.postgres import (
    get_historical_reports, get_latest_report, get_best_tips_history, run_backtest,
    get_report_by_pipeline_id, get_report_by_date,
    get_ai_responses_by_pipeline, get_ai_provider_history, get_ai_performance,
)

router = APIRouter(prefix="/api/v1", tags=["market"])
limiter = Limiter(key_func=get_remote_address)

BRT = pytz.timezone("America/Sao_Paulo")

# Market keys must match backend/collectors/screener.py::MARKET_TICKERS
# and backend/collectors/news_collector.py::MARKET_TO_COUNTRY
VALID_MARKETS = {"brasil", "eua", "alemanha", "inglaterra", "japao", "turquia",
                 "franca", "hongkong", "india", "canada", "coreia", "australia"}
# Legacy aliases kept for backwards compatibility (old frontend / external callers)
MARKET_ALIASES = {
    "b3": "brasil",
    "us": "eua",
    "usa": "eua",
    "eua": "eua",
    "brasil": "brasil",
    "alemanha": "alemanha",
    "inglaterra": "inglaterra",
    "japao": "japao",
    "turquia": "turquia",
    "franca": "franca", "hongkong": "hongkong", "india": "india",
    "canada": "canada", "coreia": "coreia", "australia": "australia",
    # old screener pseudo-markets — map to closest real market for graceful 404→redirect
    "cripto": "eua",
    "forex": "eua",
    "commodities": "eua",
    "internacional": "eua",
}


def _normalize_market(market: str) -> str | None:
    """Return canonical market key or None if truly unknown."""
    m = market.strip().lower()
    if m in VALID_MARKETS:
        return m
    # allow legacy aliases but don't expose them as valid — caller will be redirected
    return MARKET_ALIASES.get(m)

async def _get_report() -> dict | None:
    """Redis first, Postgres fallback."""
    return await get_cached_report() or await get_latest_report()

def _is_outdated(report: dict) -> bool:
    """True se generated_at for anterior à data de hoje em BRT."""
    generated_at = report.get("generated_at")
    if not generated_at:
        return True
    dt = datetime.fromisoformat(generated_at)
    # If naive, assume UTC
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=pytz.utc)
    gen_brt = dt.astimezone(BRT)
    today_brt = datetime.now(BRT).date()
    return gen_brt.date() < today_brt

@router.get("/dashboard")
@limiter.limit("30/minute")
async def get_dashboard(request: Request):
    """
    Retorna o relatório completo do dia.
    Fallback para o último relatório do PostgreSQL se o cache estiver vazio.
    """
    report = await _get_report()

    if not report:
        report = await get_latest_report()

    if not report:
        raise HTTPException(
            status_code=503,
            detail="Nenhum relatório disponível. O primeiro processamento ocorre às 10h BRT."
        )

    report["is_outdated"] = _is_outdated(report)
    return report

@router.get("/history")
@limiter.limit("20/minute")
async def get_history(request: Request, days: int = Query(30, gt=0, le=365)):
    """
    Retorna o histórico de sentimentos e scores dos últimos N dias.
    Dados recuperados do PostgreSQL.
    """
    try:
        history = await get_historical_reports(days=days)
        return {"history": history, "count": len(history)}
    except Exception as e:
        raise HTTPException(status_code=500, detail="Erro ao buscar histórico.")

@router.get("/history/report/date/{report_date}")
@limiter.limit("20/minute")
async def get_history_report_by_date(request: Request, report_date: str):
    """
    Retorna o relatório COMPLETO de uma data específica.
    Útil para o histórico no frontend.
    report_date deve estar no formato 'YYYY-MM-DD'.
    """
    import re
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", report_date):
        raise HTTPException(status_code=400, detail="report_date deve estar no formato YYYY-MM-DD")
    report = await get_report_by_date(report_date)
    if not report:
        raise HTTPException(
            status_code=404,
            detail="Nenhum relatório encontrado para a data informada."
        )
    report["is_outdated"] = True
    report["is_history"] = True
    return report

@router.get("/history/report/pipeline/{pipeline_id}")
@limiter.limit("20/minute")
async def get_history_report_by_pipeline(request: Request, pipeline_id: str):
    """
    Retorna o relatório COMPLETO pelo pipeline_id.
    Útil para debug e consulta específica.
    """
    import re
    if not re.match(r"^\d{8}_\d{6}$", pipeline_id):
        raise HTTPException(status_code=400, detail="pipeline_id inválido. Formato: YYYYMMDD_HHMMSS")
    report = await get_report_by_pipeline_id(pipeline_id)
    if not report:
        raise HTTPException(
            status_code=404,
            detail="Nenhum relatório encontrado com o pipeline_id informado."
        )
    report["is_outdated"] = True
    report["is_history"] = True
    return report

@router.get("/status")
@limiter.limit("60/minute")
async def get_status(request: Request):
    """
    Status do sistema e informações de fuso horário.
    """
    brt = pytz.timezone("America/Sao_Paulo")
    now_brt = datetime.now(brt)
    
    report = await get_cached_report()
    
    return {
        "status": "online",
        "current_time_brt": now_brt.isoformat(),
        "next_run": f"{now_brt.strftime('%Y-%m-%d')}T10:00:00-03:00",
        "has_today_report": report is not None,
        "last_pipeline_id": report.get("pipeline_id") if report else None
    }


@router.get("/news/{market}")
@limiter.limit("20/minute")
async def get_market_news(request: Request, market: str):
    canonical = _normalize_market(market)
    if canonical is None:
        raise HTTPException(status_code=400, detail=f"Mercado inválido. Válidos: {', '.join(sorted(VALID_MARKETS))}")
    if canonical != market.lower().strip() and market.lower().strip() in MARKET_ALIASES and market.lower().strip() not in VALID_MARKETS:
        # legacy alias — inform caller of canonical key
        raise HTTPException(status_code=400, detail=f"Mercado '{market}' depreciado. Use '{canonical}'. Válidos: {', '.join(sorted(VALID_MARKETS))}")
    market = canonical
    report = await _get_report()
    if not report:
        raise HTTPException(status_code=503, detail="Nenhum relatório disponível.")
    news = report.get("news", {}).get(market)
    if not news:
        raise HTTPException(status_code=404, detail=f"Notícias para '{market}' não encontradas.")
    if "error" in news:
        raise HTTPException(status_code=500, detail="Erro ao buscar notícias.")
    return news


@router.get("/screener/{market}")
@limiter.limit("20/minute")
async def get_screener(request: Request, market: str):
    canonical = _normalize_market(market)
    if canonical is None:
        raise HTTPException(status_code=400, detail=f"Mercado inválido. Válidos: {', '.join(sorted(VALID_MARKETS))}")
    if canonical != market.lower().strip() and market.lower().strip() in MARKET_ALIASES and market.lower().strip() not in VALID_MARKETS:
        raise HTTPException(status_code=400, detail=f"Mercado '{market}' depreciado. Use '{canonical}'. Válidos: {', '.join(sorted(VALID_MARKETS))}")
    market = canonical
    report = await _get_report()
    if not report:
        raise HTTPException(status_code=503, detail="Nenhum relatório disponível.")
    screener = report.get("screener", {}).get(market)
    if screener is None:
        raise HTTPException(status_code=404, detail=f"Screener para '{market}' não encontrado.")
    return screener


@router.get("/best-tips")
@limiter.limit("20/minute")
async def get_best_tips(request: Request):
    """Retorna top 5 tips por mercado (6 mercados)."""
    report = await _get_report()
    if not report:
        raise HTTPException(status_code=503, detail="Nenhum relatório disponível.")
    tips = report.get("best_tips")
    if tips is None:
        raise HTTPException(status_code=404, detail="Best Tips ainda não disponível para hoje.")
    return tips


@router.get("/best-tips/history")
@limiter.limit("20/minute")
async def get_best_tips_history_endpoint(request: Request, days: int = Query(30, gt=0, le=365)):
    """Histórico de ativos recomendados pelo AI Best Tips nos últimos N dias."""
    rows = await get_best_tips_history(days=days)
    return {"history": rows, "count": len(rows)}


@router.get("/backtest")
@limiter.limit("60/minute")
async def get_backtest(request: Request, days: int = Query(30, gt=0, le=365), min_score: int = Query(85, ge=0, le=100)):
    """Backtesting do screener: compara recomendações passadas com preços atuais."""
    try:
        result = await run_backtest(days=days, min_score=min_score)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail="Erro ao executar backtest.")


@router.get("/ai-responses/{pipeline_id}")
@limiter.limit("20/minute")
async def get_ai_responses(request: Request, pipeline_id: str):
    """Todas as respostas individuais de IA de um pipeline específico."""
    import re
    if not re.match(r"^\d{8}_\d{6}$", pipeline_id):
        raise HTTPException(status_code=400, detail="pipeline_id inválido. Formato: YYYYMMDD_HHMMSS")
    try:
        rows = await get_ai_responses_by_pipeline(pipeline_id)
    except Exception:
        raise HTTPException(status_code=503, detail="Tabela ai_responses não disponível. Execute a migração primeiro.")
    if not rows:
        raise HTTPException(
            status_code=404,
            detail="Nenhuma resposta de IA encontrada para o pipeline informado."
        )
    return {"pipeline_id": pipeline_id, "responses": rows, "count": len(rows)}


@router.get("/ai-responses/provider/{provider}")
@limiter.limit("20/minute")
async def get_ai_provider_history_endpoint(request: Request, provider: str, days: int = Query(30, gt=0, le=365)):
    """Histórico de um provider específico nos últimos N dias."""
    import re
    if not re.match(r"^[a-zA-Z0-9_\-]{1,80}$", provider):
        raise HTTPException(status_code=400, detail="provider inválido.")
    try:
        rows = await get_ai_provider_history(provider=provider, days=days)
    except Exception:
        raise HTTPException(status_code=503, detail="Tabela ai_responses não disponível. Execute a migração primeiro.")
    return {"provider": provider, "history": rows, "count": len(rows)}


@router.get("/ai-performance")
@limiter.limit("20/minute")
async def get_ai_performance_endpoint(request: Request, days: int = Query(30, gt=0, le=365)):
    """Performance comparativa: taxa de sucesso, custo médio, score por provider."""
    try:
        rows = await get_ai_performance(days=days)
    except Exception:
        raise HTTPException(status_code=503, detail="Tabela ai_responses não disponível. Execute a migração primeiro.")
    return {"days": days, "providers": rows, "count": len(rows)}


# ── Minhas IAs: IAs com chave própria do usuário ─────────────────────────────


class NewUserAI(BaseModel):
    provider: str
    model: str = Field(min_length=1, max_length=120, pattern=r"^[A-Za-z0-9._:/\-]+$")
    api_key: str = Field(min_length=8, max_length=300)
    name: Optional[str] = Field(default=None, max_length=60)

    @field_validator("provider")
    @classmethod
    def provider_conhecido(cls, v: str) -> str:
        if v not in up.PRESETS:
            raise ValueError(f"Provedor inválido. Válidos: {', '.join(up.PRESETS)}")
        return v

    @field_validator("api_key")
    @classmethod
    def chave_sem_espacos(cls, v: str) -> str:
        v = v.strip()
        if any(c.isspace() for c in v):
            raise ValueError("A chave não pode ter espaços")
        return v


class ToggleUserAI(BaseModel):
    enabled: bool


@router.get("/ai-providers/presets")
@limiter.limit("30/minute")
async def list_ai_presets(request: Request):
    """Provedores suportados (todos via API compatível com OpenAI)."""
    return {k: {f: v[f] for f in ("label", "default_model", "examples", "key_url")} for k, v in up.PRESETS.items()}


@router.get("/ai-providers")
@limiter.limit("30/minute")
async def list_user_ais(request: Request):
    return [up.public_view(r) for r in await up.list_providers()]


@router.post("/ai-providers", status_code=201)
@limiter.limit("10/minute")
async def add_user_ai(request: Request, body: NewUserAI):
    name = body.name.strip() if body.name and body.name.strip() else up.PRESETS[body.provider]["label"].split(" (")[0]
    row = await up.add_provider(name, body.provider, body.model, body.api_key)
    return up.public_view(row)


@router.post("/ai-providers/{provider_id}/test")
@limiter.limit("10/minute")
async def test_user_ai(request: Request, provider_id: int):
    row = await up.test_provider(provider_id)
    if not row:
        raise HTTPException(status_code=404, detail="IA não encontrada")
    return up.public_view(row)


@router.post("/ai-providers/{provider_id}/toggle")
@limiter.limit("20/minute")
async def toggle_user_ai(request: Request, provider_id: int, body: ToggleUserAI):
    row = await up.set_enabled(provider_id, body.enabled)
    if not row:
        raise HTTPException(status_code=404, detail="IA não encontrada")
    return up.public_view(row)


@router.post("/ai-providers/{provider_id}/delete")
@limiter.limit("10/minute")
async def delete_user_ai(request: Request, provider_id: int):
    if not await up.delete_provider(provider_id):
        raise HTTPException(status_code=404, detail="IA não encontrada")
    return {"deleted": provider_id}
