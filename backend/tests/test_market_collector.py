import pytest
from unittest.mock import MagicMock, patch
import pandas as pd
from backend.collectors.market_collector import MarketCollector

@pytest.fixture
def mock_hist_data():
    """Gera um DataFrame mockado do yfinance."""
    data = {
        "Open": [100.0, 101.0],
        "High": [102.0, 103.0],
        "Low": [99.0, 98.0],
        "Close": [101.0, 102.0],
        "Volume": [1000, 1100],
    }
    df = pd.DataFrame(data)
    df.index = pd.to_datetime(["2026-11-09", "2026-11-10"])
    return df

@pytest.mark.asyncio
async def test_collect_market_success(mock_hist_data):
    """Testa a coleta de um mercado com sucesso."""
    collector = MarketCollector()
    
    with patch("yfinance.Ticker") as mock_ticker:
        mock_instance = MagicMock()
        mock_instance.history.return_value = mock_hist_data
        mock_ticker.return_value = mock_instance
        
        config = {
            "name": "Brasil",
            "flag": "🇧🇷",
            "indices": {"ibovespa": "^BVSP"},
            "currency": "BRL",
            "timezone": "America/Sao_Paulo"
        }
        
        result = await collector._collect_market("brasil", config)
        
        assert result["market_key"] == "brasil"
        assert "ibovespa" in result["indices"]
        assert result["indices"]["ibovespa"]["current"] == 102.0
        assert result["indices"]["ibovespa"]["open"] == 101.0
        assert result["indices"]["ibovespa"]["high"] == 103.0
        assert result["indices"]["ibovespa"]["low"] == 98.0
        assert result["indices"]["ibovespa"]["volume"] == 1100
        assert result["indices"]["ibovespa"]["change_pct"] == pytest.approx(0.99, abs=0.01)
        assert isinstance(result["indices"]["ibovespa"]["history"], list)
        assert len(result["indices"]["ibovespa"]["history"]) == 2
        assert "Close" in result["indices"]["ibovespa"]["history"][0]

@pytest.mark.asyncio
async def test_collect_all_markets(mock_hist_data):
    """Testa a coleta de todos os mercados."""
    collector = MarketCollector()
    
    with patch("yfinance.Ticker") as mock_ticker:
        mock_instance = MagicMock()
        mock_instance.history.return_value = mock_hist_data
        mock_ticker.return_value = mock_instance
        
        results = await collector.collect_all_markets()
        
        assert len(results) == 12
        for extra in ("franca", "hongkong", "india", "canada", "coreia", "australia"):
            assert extra in results
        assert "brasil" in results
        assert "eua" in results
        assert "alemanha" in results
        assert "inglaterra" in results
        assert "japao" in results
        assert "turquia" in results

@pytest.mark.asyncio
async def test_collect_market_empty_data():
    """Testa comportamento quando yfinance retorna vazio — deve registrar erro informativo."""
    collector = MarketCollector()

    with patch("yfinance.Ticker") as mock_ticker:
        mock_instance = MagicMock()
        mock_instance.history.return_value = pd.DataFrame()
        mock_ticker.return_value = mock_instance

        config = {
            "name": "Brasil",
            "flag": "🇧🇷",
            "indices": {"ibovespa": "^BVSP"},
            "currency": "BRL",
            "timezone": "America/Sao_Paulo"
        }

        result = await collector._collect_market("brasil", config)
        # After retry improvement, empty hist yields an error entry instead of silent {}
        assert "ibovespa" in result["indices"]
        assert "error" in result["indices"]["ibovespa"]
        assert "Sem dados" in result["indices"]["ibovespa"]["error"]


@pytest.mark.asyncio
async def test_chart_tem_datas_e_ohlcv_e_history_continua_20():
    """O campo 'chart' (gráfico do painel) traz até 90 pregões com data;
    o 'history' usado pela volatilidade e pelas IAs continua com 20."""
    from backend.collectors.market_collector import CHART_SESSIONS
    n = 120
    df = pd.DataFrame({
        "Open": [100.0 + i for i in range(n)], "High": [101.0 + i for i in range(n)],
        "Low": [99.0 + i for i in range(n)], "Close": [100.5 + i for i in range(n)],
        "Volume": [1000 + i for i in range(n)],
    }, index=pd.bdate_range("2026-11-09", periods=n))
    collector = MarketCollector()
    with patch("yfinance.Ticker") as mock_ticker:
        mock_ticker.return_value.history.return_value = df
        result = await collector._collect_market("brasil", {"indices": {"ibovespa": "^BVSP"}, "timezone": "America/Sao_Paulo"})
    idx = result["indices"]["ibovespa"]
    assert len(idx["history"]) == 20
    assert len(idx["chart"]) == CHART_SESSIONS == 90
    last = idx["chart"][-1]
    assert set(last) == {"d", "o", "h", "l", "c", "v"}
    assert last["d"] == df.index[-1].strftime("%Y-%m-%d")
    assert last["c"] == idx["current"]
