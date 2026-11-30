import pytest
import numpy as np
from backend.analytics.volatility import VolatilityEngine

@pytest.fixture
def mock_market_data():
    """Gera dados de mercado simulados para teste."""
    # Tendência de alta leve com alguma volatilidade
    history = [100, 101, 102, 101, 103, 104, 105, 104, 106, 107, 
               108, 107, 109, 110, 111, 110, 112, 113, 114, 115]
    return {
        "brasil": {
            "name": "Brasil",
            "flag": "🇧🇷",
            "indices": {
                "ibovespa": {
                    "current": 115.0,
                    "change_pct": 0.88,
                    "history": history
                }
            }
        }
    }

def test_calculate_all_success(mock_market_data):
    """Testa o cálculo completo de volatilidade."""
    engine = VolatilityEngine()
    result = engine.calculate_all(mock_market_data)
    
    assert "brasil" in result
    res = result["brasil"]
    assert "volatility" in res
    assert res["volatility"]["annual_pct"] > 0
    assert 0 <= res["volatility"]["fear_score"] <= 100
    assert "risk_level" in res["volatility"]
    assert res["returns"]["daily"] == 0.88 # (115/114 - 1) * 100 approx

def test_bollinger_bands():
    """Testa especificamente as Bandas de Bollinger."""
    engine = VolatilityEngine()
    prices = np.array([100, 100, 100, 100, 100]) # Vol zero
    boll = engine._calculate_bollinger(prices)
    
    assert boll["upper"] == 100.0
    assert boll["lower"] == 100.0
    assert boll["middle"] == 100.0
    assert boll["percent_b"] == 0.5 # Default para divisão por zero

def test_calculate_atr():
    """Testa o cálculo do ATR com estrutura antiga (lista de floats — compatibilidade retroativa)."""
    engine = VolatilityEngine()
    index_data = {"history": [100, 110, 100, 110]}
    atr = engine._calculate_atr(index_data)
    
    assert atr["value"] > 0
    assert atr["pct"] > 0
    assert atr["interpretation"] in ["baixo", "moderado", "alto"]

def test_calculate_atr_ohlc_real():
    """Testa o cálculo do ATR com estrutura OHLC real (lista de dicts)."""
    engine = VolatilityEngine()
    index_data = {
        "history": [
            {"Open": 100.0, "High": 105.0, "Low": 98.0, "Close": 102.0, "Volume": 1000},
            {"Open": 102.0, "High": 108.0, "Low": 100.0, "Close": 105.0, "Volume": 1200},
            {"Open": 105.0, "High": 110.0, "Low": 103.0, "Close": 108.0, "Volume": 1500},
            {"Open": 108.0, "High": 112.0, "Low": 106.0, "Close": 110.0, "Volume": 1300},
        ]
    }
    atr = engine._calculate_atr(index_data)
    
    assert atr["value"] > 0
    assert atr["pct"] > 0
    assert atr["period"] == 3
    assert atr["interpretation"] in ["baixo", "moderado", "alto"]

def test_market_with_error():
    """Testa comportamento quando o dado de mercado vem com erro."""
    engine = VolatilityEngine()
    mock_data = {"brasil": {"error": "Timeout"}}
    result = engine.calculate_all(mock_data)
    
    assert "brasil" in result
    assert "error" in result["brasil"]
