"""
Scheduler que dispara o pipeline completo todos os dias às 10h BRT.
Utiliza APScheduler com timezone America/Sao_Paulo.
"""

import asyncio
import logging
import pytz
from datetime import datetime
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron      import CronTrigger

from backend.pipeline import PIPELINE_LOCK, run_daily_pipeline

# Configuração de Logs
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

BRT = pytz.timezone("America/Sao_Paulo")

def setup_scheduler() -> AsyncIOScheduler:
    """Configura e retorna o scheduler."""
    
    scheduler = AsyncIOScheduler(timezone=BRT)
    
    # Disparo diário às 10:00 BRT (Segunda a Sexta)
    scheduler.add_job(
        func=_run_pipeline_wrapper,
        trigger=CronTrigger(
            hour=10,
            minute=19,
            second=0,
            timezone=BRT,
            day_of_week="mon-fri",
        ),
        id="daily_market_analysis",
        name="Análise Diária dos 6 Mercados",
        replace_existing=True,
        misfire_grace_time=300,  # 5 minutos de tolerância
    )
    
    # LGPD: apaga o histórico de alterações das carteiras depois do prazo de retenção
    scheduler.add_job(
        func=_purge_audit_wrapper,
        trigger=CronTrigger(hour=3, minute=30, timezone=BRT),
        id="lgpd_purge_audit",
        name="LGPD: retenção do histórico das carteiras",
        replace_existing=True,
        misfire_grace_time=3600,
    )

    logger.info("Scheduler configurado: pipeline agendado para 10h19 BRT (Seg-Sex).")
    return scheduler

async def _purge_audit_wrapper():
    try:
        from backend.legal.service import purge_old_audit
        await purge_old_audit()
    except Exception as e:  # nunca derruba o scheduler
        logger.error(f"LGPD: falha na limpeza do histórico: {e}")


async def _run_pipeline_wrapper():
    """Wrapper para capturar logs do disparo do scheduler — respeita PIPELINE_LOCK."""
    brt_now = datetime.now(BRT)
    logger.info(f"🔔 GATILHO SCHEDULER: {brt_now.strftime('%d/%m/%Y %H:%M:%S BRT')}")

    if PIPELINE_LOCK.locked():
        logger.warning("⏳ Pipeline já em execução — scheduler skip (lock ocupado)")
        return

    try:
        async with PIPELINE_LOCK:
            await run_daily_pipeline()
        logger.info("✅ Pipeline executado com sucesso via Scheduler.")
    except Exception as e:
        logger.error(f"❌ Falha na execução agendada: {e}", exc_info=True)

async def start_service():
    """Inicia o loop do scheduler."""
    scheduler = setup_scheduler()
    scheduler.start()
    
    # Mantém o processo vivo
    try:
        while True:
            await asyncio.sleep(1000)
    except (KeyboardInterrupt, SystemExit):
        scheduler.shutdown()
        logger.info("Scheduler encerrado.")

if __name__ == "__main__":
    logger.info("Iniciando serviço de agendamento Traderia...")
    asyncio.run(start_service())
