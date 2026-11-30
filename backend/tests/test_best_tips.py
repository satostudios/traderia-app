"""
Testes para backend/collectors/best_tips.py
Cobre: _fetch_price_data, run_best_tips, _run_for_market, hard filters, estrutura de saída
"""

import pytest
import numpy as np
import pandas as pd
from unittest.mock import AsyncMock, MagicMock, patch


# ── _fetch_price_data ─────────────────────────────────────────────────────────

def test_fetch_price_data_returns_none_on_empty_history():
    """Se yfinance retornar DataFrame vazio, deve retornar None."""
    from backend.collectors.best_tips import _fetch_price_data

    mock_ticker = MagicMock()
    mock_ticker.history.return_value = pd.DataFrame()
    mock_ticker.info = {}

    with patch("backend.collectors.best_tips.yf.Ticker", return_value=mock_ticker):
        result = _fetch_price_data("FAKE.SA")

    assert result is None


def test_fetch_price_data_returns_none_on_insufficient_rows():
    """Com menos de 30 linhas, deve retornar None (dados insuficientes para RSI/MACD)."""
    from backend.collectors.best_tips import _fetch_price_data

    prices = [100.0 + i for i in range(20)]  # apenas 20 linhas
    hist = pd.DataFrame({
        "Close": prices, "High": [p * 1.01 for p in prices],
        "Low": [p * 0.99 for p in prices], "Open": prices, "Volume": [1000] * 20,
    })
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = hist
    mock_ticker.info = {}

    with patch("backend.collectors.best_tips.yf.Ticker", return_value=mock_ticker):
        result = _fetch_price_data("SHORT.SA")

    assert result is None


def test_fetch_price_data_returns_correct_structure():
    """Com dados suficientes, deve retornar dict com todos os campos obrigatórios."""
    from backend.collectors.best_tips import _fetch_price_data

    n = 60
    prices = [100.0 + i * 0.5 for i in range(n)]
    hist = pd.DataFrame({
        "Close": prices,
        "High": [p * 1.01 for p in prices],
        "Low": [p * 0.99 for p in prices],
        "Open": prices,
        "Volume": [10000] * n,
    })
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = hist
    mock_ticker.info = {"fiftyTwoWeekHigh": 130.0, "fiftyTwoWeekLow": 80.0}

    with patch("backend.collectors.best_tips.yf.Ticker", return_value=mock_ticker):
        result = _fetch_price_data("GOOD.SA")

    assert result is not None
    required_fields = ["close", "open", "high_14d", "low_14d", "atr", "atr_pct", "rsi", "macd", "macd_signal"]
    for field in required_fields:
        assert field in result, f"Campo '{field}' ausente no retorno de _fetch_price_data"


def test_fetch_price_data_rsi_bounds():
    """RSI retornado deve estar entre 0 e 100."""
    from backend.collectors.best_tips import _fetch_price_data

    n = 60
    prices = [100.0 + i * 1.2 for i in range(n)]
    hist = pd.DataFrame({
        "Close": prices, "High": [p * 1.01 for p in prices],
        "Low": [p * 0.99 for p in prices], "Open": prices, "Volume": [5000] * n,
    })
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = hist
    mock_ticker.info = {}

    with patch("backend.collectors.best_tips.yf.Ticker", return_value=mock_ticker):
        result = _fetch_price_data("RSI.SA")

    assert result is not None
    assert 0.0 <= result["rsi"] <= 100.0


def test_fetch_price_data_handles_yfinance_exception():
    """Exceção do yfinance deve ser capturada, retornando None sem propagar."""
    from backend.collectors.best_tips import _fetch_price_data

    with patch("backend.collectors.best_tips.yf.Ticker", side_effect=Exception("network error")):
        result = _fetch_price_data("ERROR.SA")

    assert result is None


# ── run_best_tips — estrutura de saída ────────────────────────────────────────

@pytest.mark.asyncio
async def test_run_best_tips_always_returns_dict():
    """run_best_tips deve sempre retornar um dict mesmo sem dados de mercado."""
    from backend.collectors.best_tips import run_best_tips

    with patch("backend.collectors.best_tips._call_ai", new_callable=AsyncMock) as mock_ai:
        mock_ai.return_value = None  # IA indisponível em todos os mercados
        result = await run_best_tips({}, {})

    assert isinstance(result, dict)
    assert "by_market" in result


@pytest.mark.asyncio
async def test_run_best_tips_covers_all_six_markets():
    """O resultado deve incluir dados para os 6 mercados."""
    from backend.collectors.best_tips import run_best_tips

    with patch("backend.collectors.best_tips._call_ai", new_callable=AsyncMock) as mock_ai:
        mock_ai.return_value = None
        result = await run_best_tips({}, {})

    markets = list(result["by_market"].keys())
    expected = ["brasil", "eua", "alemanha", "inglaterra", "japao", "turquia"]
    for market in expected:
        assert market in markets, f"Mercado '{market}' ausente no resultado"


@pytest.mark.asyncio
async def test_run_best_tips_returns_empty_tips_when_ai_fails():
    """Quando a IA retorna None, tips deve ser lista vazia (sem crash)."""
    from backend.collectors.best_tips import run_best_tips

    with patch("backend.collectors.best_tips._call_ai", new_callable=AsyncMock) as mock_ai:
        mock_ai.return_value = None
        result = await run_best_tips({"brasil": {"indices": {}}}, {})

    brasil = result["by_market"]["brasil"]
    assert isinstance(brasil.get("tips"), list)
    assert len(brasil["tips"]) == 0


@pytest.mark.asyncio
async def test_run_best_tips_handles_market_exception():
    """Se um mercado lançar exceção, deve registrar erro e continuar para os outros."""
    from backend.collectors.best_tips import run_best_tips

    call_count = 0

    async def mock_ai(prompt):
        nonlocal call_count
        call_count += 1
        if call_count <= 1:
            raise Exception("timeout IA")
        return None

    with patch("backend.collectors.best_tips._call_ai", side_effect=mock_ai):
        result = await run_best_tips({}, {})

    # Resultado completo deve existir para todos os 6 mercados
    assert len(result["by_market"]) == 6
    # O mercado que falhou deve ter "error" registrado
    failed_markets = [k for k, v in result["by_market"].items() if "error" in v]
    assert len(failed_markets) >= 1


# ── Hard filters (direction-aware) ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_hard_filter_rejects_long_with_high_rsi():
    """Candidato LONG com RSI > 72 deve ser rejeitado sem chamar a IA (fase 3)."""
    from backend.collectors.best_tips import _run_for_market, MARKET_META

    candidatos_json = {
        "resumo_mercado": "Mercado em alta",
        "candidatos": [
            {"ticker": "PETR4.SA", "nome": "Petrobras", "setor": "Energia",
             "score": 90, "direcao": "compra", "tendencia_pais": "alta", "forca_setor": "forte"}
        ],
    }

    # Preços com RSI alto (> 72)
    prices_overbought = {
        "close": 35.0, "open": 34.8, "high_14d": 36.0, "low_14d": 33.0,
        "atr": 0.5, "atr_pct": 1.4,
        "rsi": 78.5,  # ← acima do limite de 72
        "macd": 0.2, "macd_signal": 0.1,
        "high_52w": 40.0, "low_52w": 25.0,
    }

    ai_call_count = 0

    async def mock_ai(prompt):
        nonlocal ai_call_count
        ai_call_count += 1
        # Fase 1 retorna candidatos
        if "candidatos" in prompt or "SELECTION_PROMPT" in prompt or "stock picking" in prompt:
            return candidatos_json
        # Fase 3 não deve ser chamada
        return {"recomendar": True, "entrada": 35.0, "stop": 34.0, "alvo1": 36.5, "alvo2": 38.0,
                "risco_retorno": "1:2", "horizonte": "5-10 dias", "justificativa": "Teste", "direcao": "compra"}

    with patch("backend.collectors.best_tips._call_ai", side_effect=mock_ai), \
         patch("backend.collectors.best_tips._fetch_price_data", return_value=prices_overbought), \
         patch("backend.collectors.best_tips.MARKET_FALLBACK_TICKERS", {}):
        result = await _run_for_market("brasil", MARKET_META["brasil"], {}, {})

    # Candidato deve ter sido filtrado — tips vazias (failsafe blue-chips
    # desativado no teste p/ isolar o hard filter)
    assert result["tips"] == []


@pytest.mark.asyncio
async def test_hard_filter_rejects_short_with_low_rsi():
    """Candidato SHORT com RSI < 30 deve ser rejeitado (sobrevendido, não é bom short)."""
    from backend.collectors.best_tips import _run_for_market, MARKET_META

    candidatos_json = {
        "resumo_mercado": "Mercado em queda",
        "candidatos": [
            {"ticker": "MGLU3.SA", "nome": "Magazine Luiza", "setor": "Varejo",
             "score": 88, "direcao": "venda", "tendencia_pais": "baixa", "forca_setor": "fraco"}
        ],
    }

    prices_oversold = {
        "close": 5.0, "open": 5.1, "high_14d": 6.0, "low_14d": 4.8,
        "atr": 0.1, "atr_pct": 2.0,
        "rsi": 22.0,  # ← abaixo do limite de 30 para SHORT
        "macd": -0.05, "macd_signal": -0.03,
        "high_52w": 10.0, "low_52w": 4.5,
    }

    async def mock_ai(prompt):
        if "stock picking" in prompt:
            return candidatos_json
        return {"recomendar": True, "entrada": 5.0, "stop": 5.15, "alvo1": 4.5, "alvo2": 4.0,
                "risco_retorno": "1:2", "horizonte": "5-10 dias", "justificativa": "Teste", "direcao": "venda"}

    with patch("backend.collectors.best_tips._call_ai", side_effect=mock_ai), \
         patch("backend.collectors.best_tips._fetch_price_data", return_value=prices_oversold), \
         patch("backend.collectors.best_tips.MARKET_FALLBACK_TICKERS", {}):
        result = await _run_for_market("brasil", MARKET_META["brasil"], {}, {})

    assert result["tips"] == []


@pytest.mark.asyncio
async def test_hard_filter_rejects_extreme_atr():
    """Ativo com ATR% > 5 deve ser rejeitado para ambas as direções."""
    from backend.collectors.best_tips import _run_for_market, MARKET_META

    candidatos_json = {
        "resumo_mercado": "Alta volatilidade",
        "candidatos": [
            {"ticker": "VOLAT.SA", "nome": "Volátil SA", "setor": "Cripto",
             "score": 85, "direcao": "compra", "tendencia_pais": "lateral", "forca_setor": "neutro"}
        ],
    }

    prices_extreme_vol = {
        "close": 100.0, "open": 95.0, "high_14d": 115.0, "low_14d": 85.0,
        "atr": 6.0, "atr_pct": 6.0,  # ← acima do limite de 5%
        "rsi": 55.0, "macd": 0.5, "macd_signal": 0.3,
        "high_52w": 130.0, "low_52w": 70.0,
    }

    async def mock_ai(prompt):
        if "stock picking" in prompt:
            return candidatos_json
        return {"recomendar": True}

    with patch("backend.collectors.best_tips._call_ai", side_effect=mock_ai), \
         patch("backend.collectors.best_tips._fetch_price_data", return_value=prices_extreme_vol), \
         patch("backend.collectors.best_tips.MARKET_FALLBACK_TICKERS", {}):
        result = await _run_for_market("brasil", MARKET_META["brasil"], {}, {})

    assert result["tips"] == []


# ── Estrutura de um tip válido ────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_valid_tip_has_required_fields():
    """Um tip que passa todos os filtros deve ter todos os campos obrigatórios."""
    from backend.collectors.best_tips import _run_for_market, MARKET_META

    candidatos_json = {
        "resumo_mercado": "Mercado equilibrado",
        "candidatos": [
            {"ticker": "VALE3.SA", "nome": "Vale", "setor": "Mineração",
             "score": 92, "direcao": "compra", "tendencia_pais": "alta", "forca_setor": "forte"}
        ],
    }

    prices_valid = {
        "close": 60.0, "open": 59.5, "high_14d": 62.0, "low_14d": 57.0,
        "atr": 1.2, "atr_pct": 2.0,
        "rsi": 55.0,  # ← dentro do range aceitável
        "macd": 0.3, "macd_signal": 0.2,
        "high_52w": 75.0, "low_52w": 50.0,
    }

    setup_response = {
        "recomendar": True,
        "justificativa": "RSI equilibrado com MACD positivo.",
        "direcao": "compra",
        "entrada": 60.0,
        "stop": 58.2,
        "alvo1": 63.0,
        "alvo2": 64.8,
        "risco_retorno": "1:2",
        "horizonte": "5-10 dias",
        "consistente": True,
    }

    async def mock_ai(prompt):
        if "stock picking" in prompt:
            return candidatos_json
        return setup_response

    with patch("backend.collectors.best_tips._call_ai", side_effect=mock_ai), \
         patch("backend.collectors.best_tips._fetch_price_data", return_value=prices_valid), \
         patch("backend.collectors.best_tips.validate_trade_consistency", return_value={**setup_response, "consistente": True}), \
         patch("backend.collectors.best_tips.MARKET_FALLBACK_TICKERS", {}):
        result = await _run_for_market("brasil", MARKET_META["brasil"], {}, {})

    assert len(result["tips"]) == 1
    tip = result["tips"][0]

    required_fields = ["ticker", "nome", "setor", "score", "direcao", "entrada",
                       "stop", "alvo1", "alvo2", "risco_retorno", "horizonte",
                       "preco_atual", "rsi", "atr_pct"]
    for field in required_fields:
        assert field in tip, f"Campo obrigatório '{field}' ausente no tip"


@pytest.mark.asyncio
async def test_tips_limited_to_five():
    """run_best_tips deve retornar no máximo 5 tips por mercado."""
    from backend.collectors.best_tips import _run_for_market, MARKET_META

    # 7 candidatos válidos (limite da seleção)
    candidatos = [
        {"ticker": f"TIC{i}.SA", "nome": f"Empresa {i}", "setor": "Tecnologia",
         "score": 88, "direcao": "compra", "tendencia_pais": "alta", "forca_setor": "forte"}
        for i in range(7)
    ]
    candidatos_json = {"resumo_mercado": "Alta", "candidatos": candidatos}

    prices_valid = {
        "close": 50.0, "open": 49.0, "high_14d": 52.0, "low_14d": 48.0,
        "atr": 1.0, "atr_pct": 2.0, "rsi": 50.0,
        "macd": 0.1, "macd_signal": 0.05,
        "high_52w": 60.0, "low_52w": 40.0,
    }

    setup_response = {
        "recomendar": True, "justificativa": "Setup válido.", "direcao": "compra",
        "entrada": 50.0, "stop": 48.5, "alvo1": 52.5, "alvo2": 54.0,
        "risco_retorno": "1:2", "horizonte": "5 dias", "consistente": True,
    }

    async def mock_ai(prompt):
        if "stock picking" in prompt:
            return candidatos_json
        return setup_response

    with patch("backend.collectors.best_tips._call_ai", side_effect=mock_ai), \
         patch("backend.collectors.best_tips._fetch_price_data", return_value=prices_valid), \
         patch("backend.collectors.best_tips.validate_trade_consistency", return_value={**setup_response, "consistente": True}):
        result = await _run_for_market("brasil", MARKET_META["brasil"], {}, {})

    assert len(result["tips"]) <= 5
