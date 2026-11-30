import pytest
import pytz
from datetime import datetime
from unittest.mock import AsyncMock, patch
from backend.scheduler import setup_scheduler, _run_pipeline_wrapper

def test_scheduler_setup_timezone():
    """Verifica se o scheduler usa o fuso horário de Brasília."""
    scheduler = setup_scheduler()
    assert str(scheduler.timezone) == "America/Sao_Paulo"
    
    # Verifica se o job foi adicionado
    job = scheduler.get_job("daily_market_analysis")
    assert job is not None
    assert str(job.trigger.timezone) == "America/Sao_Paulo"

@pytest.mark.asyncio
async def test_run_pipeline_wrapper_calls_pipeline():
    """Verifica se o wrapper do scheduler chama o pipeline corretamente."""
    with patch("backend.scheduler.run_daily_pipeline", new_callable=AsyncMock) as mock_pipeline:
        await _run_pipeline_wrapper()
        assert mock_pipeline.called

def test_timezone_conversion():
    """Teste simples de sanidade para conversão BRT."""
    brt = pytz.timezone("America/Sao_Paulo")
    now = datetime.now(brt)
    assert now.tzinfo is not None
    assert "America/Sao_Paulo" in str(now.tzinfo)
