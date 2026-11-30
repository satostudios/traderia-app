"""Os 12 mercados recebem resumo das notícias por IA (os extras também)."""
from unittest.mock import AsyncMock, patch

import pytest

from backend.collectors import news_collector as nc


ARTICLES = [{"title": "Manchete", "source": {"name": "Le Monde"}, "url": "https://x"}]


@pytest.mark.asyncio
async def test_extra_market_tambem_tem_resumo_de_ia():
    with patch.object(nc, "_fetch_headlines", AsyncMock(return_value=ARTICLES)), \
         patch.object(nc, "_summarize", AsyncMock(return_value="Resumo da França.")) as summ:
        out = await nc.fetch_market_news("franca")
    summ.assert_called_once()
    assert out["summary"] == "Resumo da França."
    assert out["articles"][0]["source"] == "Le Monde"


@pytest.mark.asyncio
async def test_main_market_still_uses_ai_summary():
    with patch.object(nc, "_fetch_headlines", AsyncMock(return_value=ARTICLES)), \
         patch.object(nc, "_summarize", AsyncMock(return_value="Resumo do dia.")) as summ:
        out = await nc.fetch_market_news("brasil")
    summ.assert_called_once()
    assert out["summary"] == "Resumo do dia."
