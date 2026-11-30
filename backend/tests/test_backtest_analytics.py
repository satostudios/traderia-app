import threading
import time
from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backend.analytics import backtest as bt


def _batch(tickers):
    """DataFrame no formato devolvido por yf.download com MultiIndex."""
    idx = pd.date_range("2026-11-09", periods=2)
    cols = pd.MultiIndex.from_product([["Close"], list(tickers)])
    return pd.DataFrame(
        [[1.0] * len(tickers), [2.0] * len(tickers)],
        index=idx,
        columns=cols,
    )


@pytest.mark.asyncio
async def test_fetch_current_prices_parses_multiindex():
    with patch(
        "backend.analytics.backtest.yf.download",
        return_value=_batch(["AAA", "BBB"]),
    ):
        prices = await bt.fetch_current_prices(["AAA", "BBB"])

    assert prices == {"AAA": 2.0, "BBB": 2.0}


@pytest.mark.asyncio
async def test_fetch_current_prices_serializes_batches():
    """Downloads concorrentes faziam o yfinance devolver lotes vazios."""
    tickers = [f"T{i}" for i in range(60)]
    state = {"running": 0, "max": 0}
    lock = threading.Lock()

    def fake_download(chunk, **kwargs):
        with lock:
            state["running"] += 1
            state["max"] = max(state["max"], state["running"])
        time.sleep(0.05)
        with lock:
            state["running"] -= 1
        return _batch(list(chunk))

    with patch("backend.analytics.backtest.yf.download", side_effect=fake_download):
        prices = await bt.fetch_current_prices(tickers)

    assert state["max"] == 1
    assert len(prices) == 60


def _report(hits, day=date(2026, 11, 9)):
    return SimpleNamespace(
        report_date=day,
        report_json={"screener": {"brasil": {"hits": hits}}},
    )


def _hit(ticker, score, close=100.0, aprovado=True):
    return {
        "ticker": ticker,
        "close": close,
        "ai_analysis": {
            "score_confianca": score,
            "adequado_swing": aprovado,
            "swing_trade": {"direcao": "compra", "motivo": "teste"} if aprovado else None,
            "motivo_nao_recomendado": None if aprovado else "filtros bloquearam",
        },
    }


def test_sinais_rejeitados_e_de_hoje_ficam_fora():
    hoje = datetime.now(UTC).date()
    reports = [
        _report([_hit("AAA", 90), _hit("REJ", 90, aprovado=False)]),
        _report([_hit("HOJE", 90)], day=hoje),
    ]
    assert bt.collect_tickers(reports, 50) == ["AAA"]


def test_collect_tickers_uses_confianca_do_consenso():
    reports = [
        _report([
            _hit("AAA", 50),
            _hit("BBB", 70),
            _hit("CCC", 90),
            {"ticker": "DDD", "close": 10, "ai_analysis": None},
        ])
    ]

    assert bt.collect_tickers(reports, 50) == ["AAA", "BBB", "CCC"]
    assert bt.collect_tickers(reports, 70) == ["BBB", "CCC"]
    assert bt.collect_tickers(reports, 90) == ["CCC"]
    assert bt.collect_tickers(reports, 91) == []


@pytest.mark.asyncio
async def test_compute_backtest_reusa_precos_sem_baixar_de_novo():
    reports = [
        _report([_hit("AAA", 80, close=100.0), _hit("BBB", 80, close=100.0)])
    ]

    with patch("backend.analytics.backtest.yf.download") as download:
        result = await bt.compute_backtest(
            days=30,
            min_score=75,
            reports=reports,
            current_prices={"AAA": 110.0, "BBB": 90.0},
        )

    download.assert_not_called()
    assert result["summary"]["total"] == 2
    assert result["summary"]["wins"] == 1
    assert result["summary"]["win_rate"] == 50.0
