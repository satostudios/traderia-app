import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from datetime import datetime, timedelta, UTC
from backend.db.postgres import (
    _backtest_cache_is_fresh,
    save_daily_report,
    get_historical_reports,
)
from backend.db.redis_client import cache_report, get_cached_report

@pytest.fixture
def sample_report():
    return {
        "pipeline_id": "20261125_120000",
        "generated_at": datetime.now(UTC).isoformat(),
        "elapsed_seconds": 12.5,
        "market_data": {},
        "ai_analysis": {
            "consensus": {
                "sentimento_geral": "otimista",
                "score_confianca": 88
            }
        }
    }

@pytest.mark.asyncio
async def test_save_daily_report_logic(sample_report):
    """
    Testa a lógica de salvamento.
    Verifica se session.add é chamado corretamente dentro do bloco begin.
    """
    with patch("backend.db.postgres.AsyncSessionLocal") as mock_factory:
        mock_session = AsyncMock()

        mock_factory.return_value.__aenter__ = AsyncMock(return_value=mock_session)
        mock_factory.return_value.__aexit__ = AsyncMock()

        mock_cm = MagicMock()
        mock_cm.__aenter__ = AsyncMock()
        mock_cm.__aexit__ = AsyncMock()
        mock_session.begin = MagicMock(return_value=mock_cm)

        async def fake_flush():
            mock_session.add.call_args[0][0].id = 42
        mock_session.flush = AsyncMock(side_effect=fake_flush)

        result = await save_daily_report(sample_report)

        assert mock_session.add.called
        db_obj = mock_session.add.call_args[0][0]
        assert db_obj.pipeline_id == sample_report["pipeline_id"]
        assert db_obj.elapsed_sec == 12.5
        assert result == 42

@pytest.mark.asyncio
async def test_redis_cache_logic(sample_report):
    """Verifica se o relatório é serializado corretamente para o Redis."""
    with patch("backend.db.redis_client.get_redis_client") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_get_redis.return_value = mock_redis

        await cache_report(sample_report)

        # Uses set (no TTL) — report stays until overwritten
        assert mock_redis.set.called
        args = mock_redis.set.call_args[0]
        assert args[0] == "market_ia:daily_report"
        assert "20261125_120000" in args[1]

@pytest.mark.asyncio
async def test_get_cached_report_parse():
    """Verifica se o parser de JSON do Redis funciona."""
    with patch("backend.db.redis_client.get_redis_client") as mock_get_redis:
        mock_redis = AsyncMock()
        mock_get_redis.return_value = mock_redis
        mock_redis.get.return_value = '{"id": "test"}'
        
        result = await get_cached_report()
        assert result["id"] == "test"


def test_backtest_cache_valid_only_for_today():
    now = datetime.now(UTC)
    assert _backtest_cache_is_fresh(now, None, now.date())
    assert not _backtest_cache_is_fresh(now - timedelta(days=1), None, now.date())
    assert not _backtest_cache_is_fresh(None, None, now.date())


def test_backtest_cache_invalidated_by_newer_report():
    computed_at = datetime.now(UTC)
    today = computed_at.date()

    # relatório gerado depois do snapshot invalida o cache
    newer_report = computed_at + timedelta(minutes=5)
    assert not _backtest_cache_is_fresh(computed_at, newer_report, today)

    # snapshot posterior ao relatório continua válido
    older_report = computed_at - timedelta(minutes=5)
    assert _backtest_cache_is_fresh(computed_at, older_report, today)
