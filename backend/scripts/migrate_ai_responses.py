"""
Migration script: extracts individual AI responses from existing report_json
and inserts them into the new ai_responses table.

Run once after deploying the schema change:
    python -m backend.scripts.migrate_ai_responses

Safe to run multiple times (skips already-migrated pipelines).
"""
import asyncio
import logging
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from datetime import datetime, UTC
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession

from backend.models.database import Base, DailyReport, AIResponse

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "sqlite+aiosqlite:///./traderia.db",
)


async def migrate():
    engine = create_async_engine(DATABASE_URL, echo=False)
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    # Create ai_responses table if it doesn't exist
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("ai_responses table ensured.")

    # Find pipelines that don't have ai_responses yet
    async with async_session() as session:
        # Get all pipeline_ids that already have ai_responses
        existing = await session.execute(
            select(AIResponse.pipeline_id).distinct()
        )
        migrated_ids = {row[0] for row in existing.all()}

        # Get all daily_reports
        result = await session.execute(
            select(DailyReport).order_by(DailyReport.report_date.asc())
        )
        reports = result.scalars().all()

    migrated = 0
    skipped = 0

    for report in reports:
        if report.pipeline_id in migrated_ids:
            skipped += 1
            continue

        report_json = report.report_json or {}
        ai_analysis = report_json.get("ai_analysis", {})
        individual = ai_analysis.get("individual_analyses", {})
        costs = ai_analysis.get("costs", {}).get("by_provider", {})

        if not individual:
            skipped += 1
            continue

        async with async_session() as session:
            async with session.begin():
                for provider_name, response in individual.items():
                    cost_data = costs.get(provider_name, {})
                    usage = response.get("usage", {})
                    session.add(AIResponse(
                        report_id=report.id,
                        report_date=report.report_date,
                        pipeline_id=report.pipeline_id,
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

        migrated += 1
        logger.info(f"Migrated pipeline {report.pipeline_id} ({len(individual)} responses)")

    logger.info(f"Migration complete: {migrated} pipelines migrated, {skipped} skipped.")
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(migrate())
