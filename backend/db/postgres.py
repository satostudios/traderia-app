"""
Persistência no PostgreSQL via SQLAlchemy async.
Implementa segurança contra SQL injection e proteção contra locks.
Lógica de cálculo de backtest delegada a analytics/backtest.py.
"""
import os
import asyncio
import logging
from datetime import datetime, timedelta, UTC
from typing import List, Dict, Any

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import select, desc, event, func

from backend.models.database import Base, DailyReport, BestTip, BacktestSnapshot, AIResponse
import backend.models.reserve  # noqa: F401  (create_tables cria reserve_imports)
from backend.reserve.service import report_origin, reserve_mark
from backend.analytics.backtest import (
    compute_backtest as _compute_backtest,
    collect_tickers,
    fetch_current_prices,
)  # AUDIT-06

logger = logging.getLogger(__name__)

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "sqlite+aiosqlite:///./traderia.db"  # Fallback para SQLite local
)

# Configuração de argumentos extras para evitar locks
connect_args = {}
if DATABASE_URL.startswith("sqlite"):
    connect_args = {"timeout": 20}

engine = create_async_engine(
    DATABASE_URL, 
    echo=False,
    future=True,
    connect_args=connect_args,
    pool_recycle=3600,
    pool_timeout=30,
)

# Se for SQLite, forçamos o modo WAL para permitir leituras/escritas simultâneas
if DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine.sync_engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

AsyncSessionLocal = async_sessionmaker(
    bind=engine, 
    class_=AsyncSession, 
    expire_on_commit=False
)

async def save_daily_report(report: Dict[str, Any]) -> int:
    """Salva o relatório com proteção de sessão assíncrona. Retorna o report_id."""
    async with AsyncSessionLocal() as session:
        async with session.begin():
            gen_at_str = report.get("generated_at")
            generated_at = datetime.fromisoformat(gen_at_str) if gen_at_str else datetime.now(UTC)
            report_date  = generated_at.replace(hour=0, minute=0, second=0, microsecond=0)
            
            db_report = DailyReport(
                pipeline_id  = report.get("pipeline_id"),
                report_date  = report_date,
                generated_at = generated_at,
                report_json  = report,
                elapsed_sec  = float(report.get("elapsed_seconds", 0.0)),
            )
            session.add(db_report)
            await session.flush()
            report_id = db_report.id

            # Persist individual best_tips rows for historical querying
            by_market = report.get("best_tips", {}).get("by_market", {})
            for market_key, mdata in by_market.items():
                for tip in mdata.get("tips", []):
                    jus = tip.get("justificativa", "")
                    if isinstance(jus, list):
                        jus = " ".join(jus)
                    session.add(BestTip(
                        report=db_report,
                        report_date=report_date,
                        market_key=market_key,
                        flag=mdata.get("flag", ""),
                        ticker=tip.get("ticker", ""),
                        nome=tip.get("nome", ""),
                        pais=mdata.get("pais", ""),
                        setor=tip.get("setor", ""),
                        score=int(tip.get("score", 0)),
                        justificativa=str(jus)[:600],
                        entrada=float(tip["entrada"]) if tip.get("entrada") is not None else None,
                        stop=float(tip["stop"]) if tip.get("stop") is not None else None,
                        alvo1=float(tip["alvo1"]) if tip.get("alvo1") is not None else None,
                        alvo2=float(tip["alvo2"]) if tip.get("alvo2") is not None else None,
                        risco_retorno=tip.get("risco_retorno"),
                        horizonte=tip.get("horizonte"),
                        tendencia_pais=tip.get("tendencia_pais"),
                        forca_setor=tip.get("forca_setor"),
                        preco_atual=float(tip["preco_atual"]) if tip.get("preco_atual") is not None else None,
                        rsi=float(tip["rsi"]) if tip.get("rsi") is not None else None,
                        atr_pct=float(tip["atr_pct"]) if tip.get("atr_pct") is not None else None,
                    ))
    return report_id


async def save_ai_responses(
    report_id: int,
    pipeline_id: str,
    report_date: datetime,
    ai_analysis: Dict[str, Any],
) -> None:
    """Salva cada resposta de IA como linha separada na tabela ai_responses."""
    individual = ai_analysis.get("individual_analyses", {})
    costs = ai_analysis.get("costs", {}).get("by_provider", {})

    async with AsyncSessionLocal() as session:
        async with session.begin():
            for provider_name, response in individual.items():
                cost_data = costs.get(provider_name, {})
                usage = response.get("usage", {})
                session.add(AIResponse(
                    report_id=report_id,
                    report_date=report_date,
                    pipeline_id=pipeline_id,
                    provider=provider_name,
                    model=cost_data.get("model", provider_name),
                    success=response.get("success", False),
                    sentimento_geral=response.get("sentimento_geral", "neutro"),
                    score_confianca=int(response.get("score_confianca", 50)),
                    resumo_executivo=str(response.get("resumo_executivo", ""))[:1000],
                    response_json=response,
                    prompt_tokens=int(usage.get("prompt_tokens", 0) or 0),
                    completion_tokens=int(usage.get("completion_tokens", 0) or 0),
                    cost_usd=float(cost_data.get("cost_usd", 0.0)),
                    latency_ms=int(response.get("latency_ms", 0) or 0),
                    error_message=str(response.get("error", ""))[:500] if not response.get("success") else None,
                ))

    logger.info(f"Salvas {len(individual)} respostas de IA para pipeline {pipeline_id}")


async def get_ai_responses_by_pipeline(pipeline_id: str) -> List[Dict[str, Any]]:
    """Retorna todas as respostas de IA de um pipeline específico."""
    async with AsyncSessionLocal() as session:
        stmt = (
            select(AIResponse)
            .where(AIResponse.pipeline_id == pipeline_id)
            .order_by(AIResponse.provider)
        )
        result = await session.execute(stmt)
        rows = result.scalars().all()

    return [
        {
            "provider": r.provider,
            "model": r.model,
            "success": r.success,
            "sentimento_geral": r.sentimento_geral,
            "score_confianca": r.score_confianca,
            "resumo_executivo": r.resumo_executivo,
            "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens,
            "cost_usd": r.cost_usd,
            "latency_ms": r.latency_ms,
            "error_message": r.error_message,
        }
        for r in rows
    ]


async def get_ai_provider_history(provider: str, days: int = 30) -> List[Dict[str, Any]]:
    """Retorna histórico de um provider específico nos últimos N dias."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    async with AsyncSessionLocal() as session:
        stmt = (
            select(AIResponse)
            .where(AIResponse.provider == provider)
            .where(AIResponse.report_date >= cutoff)
            .order_by(desc(AIResponse.report_date))
        )
        result = await session.execute(stmt)
        rows = result.scalars().all()

    return [
        {
            "date": r.report_date.isoformat(),
            "pipeline_id": r.pipeline_id,
            "success": r.success,
            "sentimento_geral": r.sentimento_geral,
            "score_confianca": r.score_confianca,
            "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens,
            "cost_usd": r.cost_usd,
            "error_message": r.error_message,
        }
        for r in rows
    ]


async def get_ai_performance(days: int = 30) -> List[Dict[str, Any]]:
    """Performance comparativa: taxa de sucesso, custo médio, score por provider."""
    from sqlalchemy import func, case, cast, Numeric

    cutoff = datetime.now(UTC) - timedelta(days=days)
    async with AsyncSessionLocal() as session:
        success_ratio = func.count(case((AIResponse.success == True, 1))) / func.count()
        stmt = (
            select(
                AIResponse.provider,
                func.count().label("total_calls"),
                func.count(case((AIResponse.success == True, 1))).label("successful"),
                func.round(cast(100.0 * success_ratio, Numeric), 1).label("success_pct"),
                func.round(cast(func.avg(AIResponse.score_confianca), Numeric), 1).label("avg_score"),
                func.sum(AIResponse.prompt_tokens + AIResponse.completion_tokens).label("total_tokens"),
                func.round(cast(func.sum(AIResponse.cost_usd), Numeric), 6).label("total_cost_usd"),
            )
            .where(AIResponse.report_date >= cutoff)
            .group_by(AIResponse.provider)
            .order_by(
                func.count(case((AIResponse.success == True, 1))).desc(),
                func.avg(AIResponse.score_confianca).desc(),
            )
        )
        result = await session.execute(stmt)
        rows = result.all()

    return [
        {
            "provider": r.provider,
            "total_calls": r.total_calls,
            "successful": r.successful,
            "success_pct": float(r.success_pct) if r.success_pct else 0.0,
            "avg_score": float(r.avg_score) if r.avg_score else 0.0,
            "total_tokens": int(r.total_tokens) if r.total_tokens else 0,
            "total_cost_usd": float(r.total_cost_usd) if r.total_cost_usd else 0.0,
        }
        for r in rows
    ]

async def get_historical_reports(days: int = 30) -> List[Dict[str, Any]]:
    """Busca histórico com queries parametrizadas."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    async with AsyncSessionLocal() as session:
        stmt = (
            select(DailyReport)
            .where(DailyReport.report_date >= cutoff)
            .order_by(
                desc(DailyReport.report_date),
                desc(DailyReport.generated_at),
                desc(DailyReport.id),
            )
        )
        result = await session.execute(stmt)
        reports = result.scalars().all()

    # Reexecuções no mesmo dia geram mais de uma linha com o mesmo
    # report_date. O histórico mantém apenas a execução mais recente por dia.
    latest_by_date: Dict[Any, DailyReport] = {}
    for r in reports:
        latest_by_date.setdefault(r.report_date.date(), r)

    return [
        {
            "date": r.report_date.isoformat(),
            "pipeline_id": r.pipeline_id,
            "generated_at": r.generated_at.isoformat(),
            "summary": {
                "sentiment": r.report_json.get("ai_analysis", {}).get("consensus", {}).get("sentimento_geral"),
                "score": r.report_json.get("ai_analysis", {}).get("consensus", {}).get("score_confianca"),
            },
            # "simulado" = dia gerado pelo backfill sintético; reserva = veio do banco reserva
            "origem": report_origin(r.report_json),
            "reserva": reserve_mark(r.report_json) is not None,
        }
        for r in latest_by_date.values()
    ]

async def get_latest_report() -> Dict[str, Any] | None:
    """Retorna o report_json completo do relatório mais recente no banco."""
    async with AsyncSessionLocal() as session:
        stmt = (
            select(DailyReport)
            .order_by(
                desc(DailyReport.report_date),
                desc(DailyReport.generated_at),
                desc(DailyReport.id),
            )
            .limit(1)
        )
        result = await session.execute(stmt)
        row = result.scalars().first()
    return row.report_json if row else None

async def get_report_by_pipeline_id(pipeline_id: str) -> Dict[str, Any] | None:
    """Retorna o report_json completo de um relatório específico pelo pipeline_id."""
    async with AsyncSessionLocal() as session:
        stmt = select(DailyReport).where(DailyReport.pipeline_id == pipeline_id)
        result = await session.execute(stmt)
        row = result.scalars().first()
    return row.report_json if row else None

async def get_report_by_date(report_date_str: str) -> Dict[str, Any] | None:
    """Retorna o último report_json de uma data específica.
    report_date_str deve estar no formato 'YYYY-MM-DD'.
    """
    try:
        report_date = datetime.fromisoformat(report_date_str).date()
    except ValueError:
        return None
    
    async with AsyncSessionLocal() as session:
        start_of_day = datetime(report_date.year, report_date.month, report_date.day, 0, 0, 0, tzinfo=UTC)
        end_of_day = datetime(report_date.year, report_date.month, report_date.day, 23, 59, 59, tzinfo=UTC)
        
        stmt = (
            select(DailyReport)
            .where(DailyReport.report_date >= start_of_day)
            .where(DailyReport.report_date <= end_of_day)
            .order_by(desc(DailyReport.generated_at))
            .limit(1)
        )
        result = await session.execute(stmt)
        row = result.scalars().first()
    return row.report_json if row else None

async def create_tables():
    """Cria tabelas no banco de dados."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)


def _backtest_cache_is_fresh(
    computed_at: datetime | None,
    latest_generated_at: datetime | None,
    today,
) -> bool:
    """Cache do backtest vale até o fim do dia UTC e enquanto nenhum
    relatório mais novo que o snapshot tiver sido gerado."""
    if computed_at is None or computed_at.date() != today:
        return False
    if latest_generated_at is not None and computed_at < latest_generated_at:
        return False
    return True


async def run_backtest(days: int = 30, min_score: int = 85) -> Dict[str, Any]:
    """
    Returns backtest result. Serves from DB cache if it is newer than the
    latest report of the day, otherwise recomputes via yfinance and saves
    the snapshot. Computation logic delegated to analytics/backtest.py.
    """
    today = datetime.now(UTC).date()

    # ── Try cache first ───────────────────────────────────────────────
    # A cache do dia só vale enquanto não houver relatório mais novo que o
    # snapshot: reexecutar o pipeline no mesmo dia deve refletir no backtest.
    async with AsyncSessionLocal() as session:
        latest_generated_at = (
            await session.execute(select(func.max(DailyReport.generated_at)))
        ).scalar_one_or_none()

        stmt = (
            select(BacktestSnapshot)
            .where(
                BacktestSnapshot.days == days,
                BacktestSnapshot.min_score == min_score,
            )
            .order_by(desc(BacktestSnapshot.computed_at))
            .limit(1)
        )
        row = (await session.execute(stmt)).scalars().first()
        if _backtest_cache_is_fresh(
            row.computed_at if row else None,
            latest_generated_at,
            today,
        ):
            logger.info(f"backtest cache hit (days={days}, min_score={min_score})")
            result = dict(row.result_json)
            result["cached"] = True
            result["computed_at"] = row.computed_at.isoformat()
            return result

    # ── Fetch reports from DB, then delegate computation ─────────────
    logger.info(f"backtest computing (days={days}, min_score={min_score})...")
    reports = await _load_window_reports(days)

    result = await _compute_backtest(days=days, min_score=min_score, reports=reports)
    result["cached"] = False
    result["computed_at"] = datetime.now(UTC).isoformat()

    await _save_backtest_snapshot(days, min_score, result)
    return result


async def _load_window_reports(days: int) -> List[DailyReport]:
    """Relatórios da janela, usando só a execução mais recente de cada dia."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    async with AsyncSessionLocal() as session:
        # Reexecuções no mesmo dia duplicariam os trades; usa só o relatório
        # mais recente (maior id) de cada dia.
        latest_ids_stmt = (
            select(func.max(DailyReport.id))
            .where(DailyReport.report_date >= cutoff)
            .group_by(DailyReport.report_date)
        )
        latest_ids = set((await session.execute(latest_ids_stmt)).scalars().all())

        stmt = (
            select(DailyReport)
            .where(DailyReport.id.in_(latest_ids))
            .order_by(DailyReport.report_date.asc())
        )
        db_result = await session.execute(stmt)
        return list(db_result.scalars().all())


async def _save_backtest_snapshot(
    days: int, min_score: int, result: Dict[str, Any]
) -> None:
    """Substitui o snapshot anterior da mesma combinação dias/score."""
    async with AsyncSessionLocal() as session:
        async with session.begin():
            old = (await session.execute(
                select(BacktestSnapshot).where(
                    BacktestSnapshot.days == days,
                    BacktestSnapshot.min_score == min_score,
                )
            )).scalars().all()
            for o in old:
                await session.delete(o)
            session.add(BacktestSnapshot(
                computed_at=datetime.now(UTC),
                days=days,
                min_score=min_score,
                result_json=result,
            ))


async def get_best_tips_history(days: int = 30) -> List[Dict[str, Any]]:
    """Retorna histórico de best_tips dos últimos N dias, agrupados por data."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    async with AsyncSessionLocal() as session:
        # Reexecuções no mesmo dia criam novos report_ids. Considera apenas a
        # execução mais recente de cada dia (maior id) para não duplicar tips.
        latest_ids_stmt = (
            select(func.max(DailyReport.id))
            .where(DailyReport.report_date >= cutoff)
            .group_by(DailyReport.report_date)
        )
        latest_ids = set((await session.execute(latest_ids_stmt)).scalars().all())

        stmt = (
            select(BestTip)
            .where(
                BestTip.report_date >= cutoff,
                BestTip.report_id.in_(latest_ids),
            )
            .order_by(desc(BestTip.report_date), BestTip.market_key, desc(BestTip.score))
        )
        result = await session.execute(stmt)
        rows = result.scalars().all()

    return [
        {
            "date": r.report_date.isoformat(),
            "market_key": r.market_key,
            "flag": r.flag,
            "ticker": r.ticker,
            "nome": r.nome,
            "pais": r.pais,
            "setor": r.setor,
            "score": r.score,
            "justificativa": r.justificativa,
            "entrada": r.entrada,
            "stop": r.stop,
            "alvo1": r.alvo1,
            "alvo2": r.alvo2,
            "risco_retorno": r.risco_retorno,
            "horizonte": r.horizonte,
            "tendencia_pais": r.tendencia_pais,
            "forca_setor": r.forca_setor,
            "preco_atual": r.preco_atual,
            "rsi": r.rsi,
            "atr_pct": r.atr_pct,
        }
        for r in rows
    ]


BACKTEST_WINDOWS = (30, 60, 90)
BACKTEST_SCORES = (50, 60, 70, 75, 85, 90)


async def precompute_all_backtests():
    """Calcula e salva os backtests do dashboard para todas as combinações."""
    logger.info("Precomputando backtests para o dashboard...")
    try:
        for days in BACKTEST_WINDOWS:
            try:
                reports = await _load_window_reports(days)
                # Baixa os preços uma vez por janela, usando o menor score
                # (superconjunto dos tickers). Assim todos os thresholds da
                # mesma janela veem exatamente os mesmos preços.
                tickers = collect_tickers(reports, min(BACKTEST_SCORES))
                prices = await fetch_current_prices(tickers) if tickers else {}

                for score in BACKTEST_SCORES:
                    try:
                        result = await _compute_backtest(
                            days=days,
                            min_score=score,
                            reports=reports,
                            current_prices=prices,
                        )
                        result["cached"] = False
                        result["computed_at"] = datetime.now(UTC).isoformat()
                        await _save_backtest_snapshot(days, score, result)
                        logger.info(
                            f"Backtest precomputado: {days}d / {score}% "
                            f"({result['summary']['total']} trades)"
                        )
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:
                        logger.error(
                            f"Erro ao precomputar backtest {days}d / {score}%: {e}"
                        )
            except asyncio.CancelledError:
                raise
            except Exception as e:
                logger.error(f"Erro ao precomputar janela {days}d: {e}")
    except asyncio.CancelledError:
        logger.info("Precomputação de backtests cancelada (event loop encerrando).")
        raise
