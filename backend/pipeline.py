"""
Pipeline principal: coleta → volatilidade → IAs → salva → cache.
Orquestra o fluxo completo de dados do Traderia.
"""

import asyncio
import logging
from datetime import datetime, UTC
from typing import Dict, Any

from backend.collectors.market_collector import MarketCollector
from backend.analytics.volatility        import VolatilityEngine
from backend.ai_engine.orchestrator      import AIOrchestrator
from backend.ai_engine.litellm_client   import await_ollama_idle
from backend.collectors.news_collector   import fetch_market_news, MARKET_TO_COUNTRY
from backend.collectors.screener         import run_all_screeners
from backend.collectors.best_tips        import run_best_tips
from backend.db.postgres import save_daily_report, save_ai_responses, precompute_all_backtests
from backend.db.redis_client             import cache_report

logger = logging.getLogger(__name__)

# Global lock — shared with main.py and scheduler.py to prevent duplicate concurrent runs (H8)
PIPELINE_LOCK = asyncio.Lock()


async def run_daily_pipeline(background_backtests: bool = True) -> Dict[str, Any]:
    """
    Executa o pipeline completo de análise diária.
    Retorna o relatório gerado.

    background_backtests:
        True  → API/scheduler: precomputa backtests em background (padrão).
        False → execução avulsa via CLI: aguarda o precompute antes de retornar.
                Sem isso, o `asyncio.run()` do chamador encerra o event loop
                assim que a pipeline retorna e cancela a task de background
                ("Backtest precompute cancelado").
    """
    start_time = datetime.now(UTC)
    pipeline_id = start_time.strftime("%Y%m%d_%H%M%S")
    
    logger.info(f"[{pipeline_id}] Iniciando pipeline diário...")

    # Timeout global de segurança. Garante que o PIPELINE_LOCK seja sempre
    # liberado mesmo que alguma etapa trave indefinidamente.
    # 3h: com apenas Ollama local (qwen2.5:3b em CPU), o pipeline completo leva
    # ~2h (news ~7min + orchestrator ~10min + screener ~40min + best_tips ~60min).
    # Com APIs externas funcionando normais levaria ~15-20 min.
    PIPELINE_GLOBAL_TIMEOUT = 3 * 60 * 60  # 3 horas

    try:
        return await asyncio.wait_for(
            _run_pipeline_impl(pipeline_id, start_time, background_backtests),
            timeout=PIPELINE_GLOBAL_TIMEOUT,
        )
    except asyncio.TimeoutError:
        logger.error(
            f"[{pipeline_id}] Pipeline excedeu timeout global de {PIPELINE_GLOBAL_TIMEOUT//60} minutos — "
            "abortando para liberar o PIPELINE_LOCK. Próxima execução será agendada normalmente."
        )
        raise


async def _run_pipeline_impl(
    pipeline_id: str,
    start_time: datetime,
    background_backtests: bool = True,
) -> Dict[str, Any]:
    """Implementação interna do pipeline — chamada com timeout global por run_daily_pipeline()."""
    try:
        # 1. Coleta de dados
        collector = MarketCollector()
        market_data = await collector.collect_all_markets()
        
        # 2. Cálculo de Volatilidade
        vol_engine = VolatilityEngine()
        volatility_data = vol_engine.calculate_all(market_data)
        
        # 3. News collection + AI summary (once per day, all 6 markets in parallel)
        # GRATUIDADE_IA: drena o Ollama ANTES de começar — o backlog de gerações
        # fantasmas (clientes que deram timeout) pode estar cheio da execução
        # anterior; começar com a fila atolada faz TODAS as chamadas de news
        # estourarem enquanto esperam (e cada abort ainda adiciona mais fantasma).
        logger.info(f"[{pipeline_id}] Etapa 3/5: Aguardando Ollama ocioso...")
        await await_ollama_idle()
        logger.info(f"[{pipeline_id}] Etapa 3/5: Coletando notícias e resumos IA...")
        news_results = await asyncio.gather(
            *[fetch_market_news(m) for m in MARKET_TO_COUNTRY.keys()],
            return_exceptions=True
        )
        news_by_market = {}
        for market, result in zip(MARKET_TO_COUNTRY.keys(), news_results):
            news_by_market[market] = result if not isinstance(result, Exception) else {"error": str(result)}

        # 4. Análise Multi-IA + Screener + Best Tips.
        # SEQUENCIAL: o modelo local (Ollama/opencode) é single-thread em CPU.
        # Rodar os 3 em paralelo disputaria o Ollama e estouraria as janelas de
        # consenso → análises/faltando. Sequencial divide o CPU de forma
        # previsível (branch GRATUIDADE_IA). Entre fases, drena o Ollama para
        # não começar uma fase com o servidor cheio de trabalho fantasma da
        # anterior (aborts continuam processando no FIFO).
        orchestrator = AIOrchestrator()
        logger.info(f"[{pipeline_id}] Etapa 4/5: Aguardando Ollama ocioso...")
        await await_ollama_idle()
        logger.info(f"[{pipeline_id}] Etapa 4/5: Análise Multi-IA...")
        ai_result = await orchestrator.analyze_markets(market_data, volatility_data)
        logger.info(f"[{pipeline_id}] Etapa 4/5: Aguardando Ollama ocioso...")
        await await_ollama_idle()
        logger.info(f"[{pipeline_id}] Etapa 4/5: Screener técnico...")
        screener_result = await run_all_screeners()
        logger.info(f"[{pipeline_id}] Etapa 4/5: Aguardando Ollama ocioso...")
        await await_ollama_idle()
        logger.info(f"[{pipeline_id}] Etapa 4/5: Best Tips...")
        tips_result = await run_best_tips(market_data, volatility_data)

        if isinstance(ai_result, Exception):
            logger.error(f"[{pipeline_id}] Análise Multi-IA falhou: {ai_result}")
            ai_analysis = {"error": str(ai_result), "markets": {}}
        else:
            ai_analysis = ai_result

        if isinstance(screener_result, Exception):
            logger.error(f"[{pipeline_id}] Screener falhou: {screener_result}")
            screener_data = {"error": str(screener_result)}
        else:
            screener_data = screener_result

        if isinstance(tips_result, Exception):
            logger.error(f"[{pipeline_id}] Best Tips falhou: {tips_result}")
            best_tips_data = {"error": str(tips_result)}
        else:
            best_tips_data = tips_result
        
        # 5. Consolidação do Relatório
        end_time = datetime.now(UTC)
        elapsed = (end_time - start_time).total_seconds()

        costs = ai_analysis.pop("costs", {})
        improvements = ai_analysis.pop("improvements", {})

        logger.info(
            f"[{pipeline_id}] Custo total IAs: ${costs.get('total_cost_usd', 0):.6f} "
            f"| Tokens: {costs.get('total_tokens', 0)} "
            f"| Calls: {costs.get('total_calls', 0)}"
        )

        if improvements.get("issues"):
            for issue in improvements["issues"]:
                logger.warning(f"[{pipeline_id}] [MLOPS] {issue}")
        if improvements.get("recommendations"):
            for rec in improvements["recommendations"]:
                logger.info(f"[{pipeline_id}] [MLOPS] Recomendação: {rec}")

        report = {
            "pipeline_id": pipeline_id,
            "generated_at": end_time.isoformat(),
            "elapsed_seconds": round(elapsed, 2),
            "market_data": market_data,
            "volatility": volatility_data,
            "ai_analysis": ai_analysis,
            "news": news_by_market,
            "screener": screener_data,
            "best_tips": best_tips_data,
            "mlops": {
                "costs": costs,
                "improvements": improvements,
            },
        }
        
        # 6. Persistência
        report_date = end_time.replace(hour=0, minute=0, second=0, microsecond=0)
        report_id = await save_daily_report(report)
        try:
            await save_ai_responses(
                report_id=report_id,
                pipeline_id=pipeline_id,
                report_date=report_date,
                # "costs" foi movido para report["mlops"]; devolve aqui para
                # que cada linha de ai_responses receba o custo do provedor
                ai_analysis={**ai_analysis, "costs": costs},
            )
        except Exception as e:
            # Don't crash pipeline if ai_responses table missing (graceful degradation)
            logger.warning(f"[{pipeline_id}] save_ai_responses falhou (tabela ausente?): {e}")
        await cache_report(report)

        # 7. Backtesting Precomputation — em background na API/scheduler para não
        # bloquear a resposta (AUDIT-08). Em execução CLI, aguardamos: o
        # `asyncio.run()` do chamador encerra o loop e cancelaria a task.
        if background_backtests:
            task = asyncio.create_task(precompute_all_backtests())

            def _on_backtest_done(t: asyncio.Task) -> None:
                if t.cancelled():
                    logger.warning(f"[{pipeline_id}] Backtest precompute cancelado (event loop encerrando).")
                elif t.exception():
                    logger.error(f"[{pipeline_id}] Backtest precompute failed: {t.exception()}")

            task.add_done_callback(_on_backtest_done)
            logger.info(f"[{pipeline_id}] Backtests agendados para precomputação em background.")
        else:
            logger.info(f"[{pipeline_id}] Precomputando backtests (aguardando conclusão)...")
            try:
                await precompute_all_backtests()
                logger.info(f"[{pipeline_id}] Backtests precomputados.")
            except Exception as e:
                # Falha no cache de backtest não invalida o relatório já salvo.
                logger.error(f"[{pipeline_id}] Backtest precompute failed: {e}")
        
        logger.info(f"[{pipeline_id}] Pipeline finalizado com sucesso em {elapsed}s.")
        return report

    except Exception as e:
        logger.error(f"[{pipeline_id}] Falha crítica no pipeline: {str(e)}", exc_info=True)
        raise
