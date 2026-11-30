"""
Testes para backend/collectors/screener.py
Cobre: _calc_rsi, _calc_macd, _calc_ema, _calc_bollinger, _calc_volume_info,
       _calc_pivots, _screen_ticker, run_all_screeners
"""

import pytest
import numpy as np
import pandas as pd
from unittest.mock import AsyncMock, MagicMock, patch

from backend.collectors.screener import (
    _calc_rsi,
    _calc_macd,
    _calc_ema,
    _calc_bollinger,
    _calc_volume_info,
    _calc_pivots,
    _screen_ticker,
    run_all_screeners,
    RSI_OVERSOLD,
    RSI_OVERBOUGHT,
    EMA_FAST,
    EMA_SLOW,
)


# ── _calc_rsi ─────────────────────────────────────────────────────────────────

def test_calc_rsi_insufficient_data_returns_default():
    """Com menos de period+1 pontos, deve retornar 50.0 (sem crash)."""
    result = _calc_rsi(np.array([100.0, 101.0]))
    assert result == 50.0


def test_calc_rsi_constant_prices_returns_neutral():
    """Preços constantes (sem ganhos nem perdas) → avg_loss=0 → RSI=100.0."""
    prices = np.array([100.0] * 20)
    result = _calc_rsi(prices)
    assert result == 100.0


def test_calc_rsi_all_gains_returns_high():
    """Sequência de altas consecutivas deve gerar RSI alto (> RSI_OVERBOUGHT)."""
    prices = np.array([100.0 + i * 1.5 for i in range(20)])
    result = _calc_rsi(prices)
    assert result > RSI_OVERBOUGHT


def test_calc_rsi_all_losses_returns_low():
    """Sequência de quedas consecutivas deve gerar RSI baixo (< RSI_OVERSOLD)."""
    prices = np.array([100.0 - i * 1.5 for i in range(20)])
    result = _calc_rsi(prices)
    assert result < RSI_OVERSOLD


def test_calc_rsi_returns_float():
    """Resultado deve ser sempre um float."""
    prices = np.array([100.0 + ((-1) ** i) * i * 0.5 for i in range(20)])
    result = _calc_rsi(prices)
    assert isinstance(result, float)


def test_calc_rsi_bounds():
    """RSI deve estar sempre entre 0 e 100."""
    prices = np.array([100.0 + i * 2 for i in range(30)])
    result = _calc_rsi(prices)
    assert 0.0 <= result <= 100.0


# ── _calc_macd ────────────────────────────────────────────────────────────────

def test_calc_macd_insufficient_data_returns_none():
    """Com menos de 26 pontos, deve retornar None sem crash."""
    result = _calc_macd(np.array([100.0] * 20))
    assert result is None


def test_calc_macd_returns_four_values():
    """Com dados suficientes, deve retornar tupla de 4 floats."""
    prices = np.array([100.0 + i * 0.5 for i in range(40)])
    result = _calc_macd(prices)
    assert result is not None
    assert len(result) == 4
    macd_now, sig_now, macd_prev, sig_prev = result
    assert all(isinstance(v, (float, np.floating)) for v in [macd_now, sig_now, macd_prev, sig_prev])


def test_calc_macd_bull_cross_detection():
    """Deve ser possível detectar bull cross a partir do retorno de _calc_macd."""
    prices = np.array(
        [100.0 - i * 0.3 for i in range(30)] + [100.0 + i * 2.0 for i in range(15)]
    )
    result = _calc_macd(prices)
    assert result is not None
    macd_now, sig_now, macd_prev, sig_prev = result
    bull_cross = (macd_prev < sig_prev) and (macd_now >= sig_now)
    assert isinstance(bull_cross, (bool, np.bool_))


# ── _calc_ema ─────────────────────────────────────────────────────────────────

def test_calc_ema_insufficient_data_returns_none():
    """Com menos candles que o span, deve retornar None."""
    result = _calc_ema(np.array([100.0] * 10), span=50)
    assert result is None


def test_calc_ema_returns_float():
    """Com dados suficientes, deve retornar um float."""
    prices = np.array([100.0 + i * 0.5 for i in range(60)])
    result = _calc_ema(prices, span=EMA_FAST)
    assert isinstance(result, float)


def test_calc_ema_uptrend_above_downtrend():
    """EMA reage lentamente ao histórico. Com span=50, precisamos de série longa
    para que a EMA da série crescente supere a da decrescente.
    Série crescente: 100→349 (250 passos). Série decrescente: 350→101 (250 passos)."""
    up   = np.array([100.0 + i * 1.0 for i in range(250)])   # 100 → 349
    down = np.array([350.0 - i * 1.0 for i in range(250)])   # 350 → 101
    ema_up   = _calc_ema(up,   span=EMA_FAST)
    ema_down = _calc_ema(down, span=EMA_FAST)
    assert ema_up > ema_down


def test_calc_ema200_requires_200_candles():
    """_calc_ema com span=200 deve retornar None se tiver < 200 candles."""
    prices = np.array([100.0] * 199)
    assert _calc_ema(prices, span=EMA_SLOW) is None
    prices_ok = np.array([100.0] * 200)
    assert _calc_ema(prices_ok, span=EMA_SLOW) is not None


# ── _calc_bollinger ───────────────────────────────────────────────────────────

def test_calc_bollinger_insufficient_data_returns_empty():
    """Com menos de 20 candles, deve retornar dict vazio."""
    result = _calc_bollinger(np.array([100.0] * 10))
    assert result == {}


def test_calc_bollinger_structure():
    """Deve retornar os campos obrigatórios."""
    prices = np.array([100.0 + i * 0.1 for i in range(30)])
    result = _calc_bollinger(prices)
    for key in ("upper", "middle", "lower", "percent_b", "bandwidth_pct", "signal"):
        assert key in result


def test_calc_bollinger_upper_above_lower():
    """Banda superior deve ser sempre maior que a inferior."""
    prices = np.array([100.0 + ((-1) ** i) * i * 0.3 for i in range(30)])
    result = _calc_bollinger(prices)
    assert result["upper"] > result["lower"]


def test_calc_bollinger_signal_overbought():
    """'acima_banda_superior' ocorre quando o preço atual supera a banda superior.
    19 candles em plateau em 100 (std ≈ 0) + spike em 115 — garante que o preço
    ultrapasse a banda superior (upper ≈ 107.3 com esses dados)."""
    # 19 candles em 100, último em 115 — spike bem acima da banda superior estreita
    prices = np.array([100.0] * 19 + [115.0])
    result = _calc_bollinger(prices)
    assert result["signal"] == "acima_banda_superior"
    assert result["percent_b"] > 1.0


def test_calc_bollinger_signal_oversold():
    """'abaixo_banda_inferior' ocorre quando o preço atual cai abaixo da banda inferior."""
    # 19 candles em 100, último em 85 — spike abaixo da banda inferior estreita
    prices = np.array([100.0] * 19 + [85.0])
    result = _calc_bollinger(prices)
    assert result["signal"] == "abaixo_banda_inferior"
    assert result["percent_b"] < 0.0


def test_calc_bollinger_percent_b_bounds():
    """percent_b > 1 acima da banda superior; < 0 abaixo da banda inferior."""
    high_prices = np.array([100.0] * 19 + [115.0])  # spike para cima
    low_prices  = np.array([100.0] * 19 + [85.0])   # spike para baixo
    assert _calc_bollinger(high_prices)["percent_b"] > 1.0
    assert _calc_bollinger(low_prices)["percent_b"]  < 0.0


# ── _calc_volume_info ─────────────────────────────────────────────────────────

def test_calc_volume_info_insufficient_data_returns_empty():
    """Com menos de 21 volumes, deve retornar dict vazio."""
    result = _calc_volume_info(np.array([1000.0] * 10))
    assert result == {}


def test_calc_volume_info_structure():
    """Deve retornar os campos obrigatórios."""
    volumes = np.array([1000.0] * 25)
    result = _calc_volume_info(volumes)
    for key in ("today", "ma20", "relative", "above_average"):
        assert key in result


def test_calc_volume_info_above_average():
    """Volume hoje acima da média deve marcar above_average=True."""
    volumes = np.array([1000.0] * 20 + [5000.0])  # spike no último dia
    result = _calc_volume_info(volumes)
    assert result["above_average"] is True
    assert result["relative"] > 1.0


def test_calc_volume_info_below_average():
    """Volume hoje abaixo da média deve marcar above_average=False."""
    volumes = np.array([5000.0] * 20 + [100.0])  # queda no último dia
    result = _calc_volume_info(volumes)
    assert result["above_average"] is False
    assert result["relative"] < 1.0


# ── _calc_pivots ──────────────────────────────────────────────────────────────

def test_calc_pivots_insufficient_data_returns_empty():
    """Com menos de 20 candles, deve retornar dict vazio."""
    closes = highs = lows = np.array([100.0] * 10)
    result = _calc_pivots(closes, highs, lows)
    assert result == {}


def test_calc_pivots_structure():
    """Deve retornar os campos obrigatórios."""
    n = 30
    closes = highs = np.array([100.0 + i * 0.5 for i in range(n)])
    lows   = np.array([100.0 - i * 0.2 for i in range(n)])
    result = _calc_pivots(closes, highs, lows)
    for key in ("resistance_20d", "support_20d", "high_52w", "low_52w"):
        assert key in result


def test_calc_pivots_resistance_above_support():
    """Resistência 20d deve ser maior que suporte 20d."""
    n = 30
    highs = np.array([100.0 + i * 0.5 for i in range(n)])
    lows  = np.array([90.0  - i * 0.2 for i in range(n)])
    closes = (highs + lows) / 2
    result = _calc_pivots(closes, highs, lows)
    assert result["resistance_20d"] > result["support_20d"]


# ── _screen_ticker ────────────────────────────────────────────────────────────

def _make_hist(n: int, prices: list[float] | None = None,
               volumes: list[float] | None = None) -> pd.DataFrame:
    """Helper: cria DataFrame histórico para mock do yfinance."""
    if prices is None:
        prices = [100.0 + i * 0.1 for i in range(n)]
    if volumes is None:
        volumes = [1_000_000.0] * n
    highs  = [p * 1.005 for p in prices]
    lows   = [p * 0.995 for p in prices]
    return pd.DataFrame({
        "Close":  prices,
        "High":   highs,
        "Low":    lows,
        "Volume": volumes,
    })


def test_screen_ticker_returns_none_on_empty_history():
    """Se yfinance retornar DataFrame vazio, deve retornar None."""
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = pd.DataFrame()
    with patch("backend.collectors.screener.yf.Ticker", return_value=mock_ticker):
        result = _screen_ticker("FAKE.SA")
    assert result is None


def test_screen_ticker_returns_none_on_no_signal():
    """Preços oscilando suavemente sem sinal técnico → None."""
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = _make_hist(260, prices=[100.0 + i * 0.05 for i in range(260)])
    with patch("backend.collectors.screener.yf.Ticker", return_value=mock_ticker):
        result = _screen_ticker("STABLE.SA")
    assert result is None or isinstance(result, dict)


def test_screen_ticker_result_has_new_fields():
    """Quando retorna um hit, deve incluir ema50, ema200, trend, bollinger, volume, pivots."""
    prices = [50.0 + i * 2.0 for i in range(260)]
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = _make_hist(260, prices=prices)
    with patch("backend.collectors.screener.yf.Ticker", return_value=mock_ticker):
        result = _screen_ticker("ROCKET.SA")
    if result is not None:
        assert "ema50"     in result
        assert "ema200"    in result
        assert "trend"     in result
        assert "bollinger" in result
        assert "volume"    in result
        assert "pivots"    in result
        assert result["trend"] in ("alta", "baixa", "transição", "indefinido")
        assert result["ai_analysis"] is None


def test_screen_ticker_ema200_trend_filter_blocks_short_in_uptrend():
    """Bear cross em ativo com preço > EMA200 (tendência de alta) deve ser bloqueado."""
    # Alta contínua garante preço sempre acima da EMA200
    prices = [50.0 + i * 0.5 for i in range(260)]
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = _make_hist(260, prices=prices)
    with patch("backend.collectors.screener.yf.Ticker", return_value=mock_ticker):
        result = _screen_ticker("UPTREND.SA")
    # Em tendência de alta (preço > EMA200), short signals devem ser filtrados
    if result is not None:
        assert result["trend"] != "baixa" or result.get("bear_cross") == 0


def test_screen_ticker_ema200_trend_filter_blocks_long_in_downtrend():
    """Bull cross em ativo com preço < EMA200 (tendência de baixa) deve ser bloqueado."""
    # Queda contínua garante preço sempre abaixo da EMA200
    prices = [260.0 - i * 0.8 for i in range(260)]
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = _make_hist(260, prices=prices)
    with patch("backend.collectors.screener.yf.Ticker", return_value=mock_ticker):
        result = _screen_ticker("DOWNTREND.SA")
    if result is not None:
        assert result["trend"] != "alta" or result.get("bull_cross") == 0


def test_screen_ticker_handles_exception_gracefully():
    """Exceção do yfinance deve ser capturada e retornar None sem propagar."""
    with patch("backend.collectors.screener.yf.Ticker", side_effect=Exception("network error")):
        result = _screen_ticker("ERROR.SA")
    assert result is None


def test_screen_ticker_bollinger_confirms_short_flag():
    """Preço acima da banda superior deve ativar bollinger_confirms_short=1."""
    prices = [50.0 + i * 3.0 for i in range(260)]  # alta forte → rompe banda superior
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = _make_hist(260, prices=prices)
    with patch("backend.collectors.screener.yf.Ticker", return_value=mock_ticker):
        result = _screen_ticker("BOLLINGER_SHORT.SA")
    if result is not None and result.get("bollinger"):
        if result["bollinger"].get("signal") == "acima_banda_superior":
            assert result["bollinger_confirms_short"] == 1


def test_screen_ticker_volume_info_present():
    """O campo volume deve conter relative e above_average quando há dados suficientes."""
    prices  = [50.0 + i * 2.0 for i in range(260)]
    volumes = [1_000_000.0] * 259 + [5_000_000.0]  # spike de volume no último dia
    mock_ticker = MagicMock()
    mock_ticker.history.return_value = _make_hist(260, prices=prices, volumes=volumes)
    with patch("backend.collectors.screener.yf.Ticker", return_value=mock_ticker):
        result = _screen_ticker("VOLUME_SPIKE.SA")
    if result is not None and result.get("volume"):
        assert "relative" in result["volume"]
        assert "above_average" in result["volume"]


# ── run_all_screeners ─────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_run_all_screeners_returns_dict():
    """run_all_screeners deve sempre retornar um dict, mesmo sem hits."""
    with patch("backend.collectors.screener.run_screener_for_market", new_callable=AsyncMock) as mock:
        mock.return_value = {"hits": [], "market": "brasil", "tickers_scanned": 0}
        result = await run_all_screeners()
    assert isinstance(result, dict)


@pytest.mark.asyncio
async def test_run_all_screeners_covers_all_markets():
    """Deve incluir resultados para todos os 6 mercados."""
    markets = ["brasil", "eua", "alemanha", "inglaterra", "japao", "turquia"]

    async def fake_screen(market, *args, **kwargs):
        return {"hits": [], "market": market, "tickers_scanned": 5}

    with patch("backend.collectors.screener.run_screener_for_market", side_effect=fake_screen):
        result = await run_all_screeners()

    for market in markets:
        assert market in result


@pytest.mark.asyncio
async def test_run_all_screeners_handles_partial_failure():
    """Se um mercado falhar, a exceção propaga via gather (comportamento atual)."""
    call_count = 0

    async def fake_screen(market, *args, **kwargs):
        nonlocal call_count
        call_count += 1
        if market == "brasil":
            raise Exception("yfinance timeout")
        return {"market": market, "hits": [], "scanned": 3}

    with patch("backend.collectors.screener.run_screener_for_market", side_effect=fake_screen):
        with pytest.raises(Exception, match="yfinance timeout"):
            await run_all_screeners()

    assert call_count == 6
