"""
Cache Redis — armazena o relatório mais recente do dia para acesso ultrarrápido.
Implementa expiração automática e segurança via sanitização de JSON.
"""

import json
import os
import redis.asyncio as aioredis
from typing import Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)

# Configurações de conexão (Segurança: usar env vars)
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
CACHE_KEY = "market_ia:daily_report"
CACHE_TTL = 60 * 60 * 18  # 18 horas de validade (expira antes da próxima execução)

_redis_pool = None

async def get_redis_client():
    """Retorna um cliente Redis do pool compartilhado."""
    global _redis_pool
    if _redis_pool is None:
        _redis_pool = aioredis.from_url(
            REDIS_URL,
            decode_responses=True,
            socket_timeout=5.0,
            retry_on_timeout=True,
            max_connections=50,
        )
        logger.info("Conexão Redis estabelecida.")
    return _redis_pool

async def cache_report(report: Dict[str, Any]) -> None:
    """Salva o relatório no Redis sem TTL — sobrescrito atomicamente pelo próximo pipeline."""
    global _redis_pool
    try:
        client = await get_redis_client()
        await client.set(CACHE_KEY, json.dumps(report, ensure_ascii=False))
        logger.info(f"Relatório {report.get('pipeline_id')} cacheado com sucesso.")
    except Exception as e:
        logger.error(f"Erro ao cachear relatório no Redis: {e}")
        _redis_pool = None  # força reconexão na próxima chamada

async def get_cached_report() -> Optional[Dict[str, Any]]:
    """Recupera o relatório do cache. Retorna None se indisponível (Redis down ou vazio)."""
    global _redis_pool
    try:
        client = await get_redis_client()
        data = await client.get(CACHE_KEY)
        if data:
            return json.loads(data)
    except Exception as e:
        logger.error(f"Erro ao recuperar dados do Redis: {e}")
        _redis_pool = None  # força reconexão na próxima chamada
    return None

async def close_redis():
    """Fecha a conexão com o Redis de forma segura."""
    global _redis_pool
    if _redis_pool:
        await _redis_pool.aclose()
        _redis_pool = None
