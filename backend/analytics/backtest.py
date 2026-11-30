"""
Lógica de backtesting — separada da camada de persistência.
Responsabilidade: calcular performance histórica das recomendações do screener.
"""

import asyncio
import logging
from datetime import datetime, timedelta, UTC
from typing import Any, Dict, List, Set

import pandas as pd
import yfinance as yf

logger = logging.getLogger(__name__)

# yfinance não lida bem com downloads paralelos: a segunda chamada
# concorrente costuma voltar vazia e os trades somem sem erro. Mantém os
# lotes, mas processa um por vez.
_FETCH_SEMAPHORE = asyncio.Semaphore(1)

# Variação (%) abaixo da qual o trade conta como empate: diferenças de
# arredondamento não devem virar vitória ou derrota.
TIE_THRESHOLD_PCT = 0.05


def _build_recommendations(
    reports: List[Any], min_score: int
) -> tuple[List[Dict], Set[str]]:
    """Extrai do screener as recomendações aprovadas pela IA com score >= min_score.

    Só entram hits com adequado_swing ou adequado_day (sinais que a IA
    rejeitou não são recomendações). Relatórios de hoje ficam de fora:
    o preço de entrada ainda é o preço atual, não há o que medir.
    """
    recommendations: List[Dict] = []
    all_tickers: Set[str] = set()
    today = datetime.now(UTC).date()

    for row in reports:
        day = row.report_date
        if isinstance(day, datetime):
            day = day.date()
        if day >= today:
            continue
        rj = row.report_json
        screener = rj.get("screener", {})
        for market, mdata in screener.items():
            for hit in mdata.get("hits", []):
                ai = hit.get("ai_analysis")
                if not ai or not isinstance(ai, dict):
                    continue
                if ai.get("adequado_swing"):
                    setup = ai.get("swing_trade") or {}
                elif ai.get("adequado_day"):
                    setup = ai.get("day_trade") or {}
                else:
                    continue
                score = ai.get("score_confianca") or ai.get("confidence_score")
                if not score or score < min_score:
                    continue
                ticker = hit.get("ticker")
                entry = hit.get("close")
                if not ticker or not entry:
                    continue
                direction = "venda" if setup.get("direcao") == "venda" else "compra"
                recommendations.append(
                    {
                        "date": row.report_date.strftime("%Y-%m-%d"),
                        "ticker": ticker,
                        "entry_price": float(entry),
                        "score": score,
                        "direction": direction,
                        "market": market,
                        "reason": setup.get("motivo"),
                    }
                )
                all_tickers.add(ticker)

    return recommendations, all_tickers


def collect_tickers(reports: List[Any], min_score: int) -> List[str]:
    """Tickers necessários para calcular o backtest com o score informado."""
    _, tickers = _build_recommendations(reports, min_score)
    return sorted(tickers)


async def compute_backtest(
    days: int,
    min_score: int,
    reports: List[Any],  # lista de DailyReport ORM objects
    current_prices: Dict[str, float] | None = None,
) -> Dict[str, Any]:
    """
    Calcula performance das recomendações do screener nos últimos `days` dias
    com score >= min_score, comparando preço de entrada com preço atual.

    Args:
        days: janela histórica em dias
        min_score: score mínimo de confiança da IA para incluir no backtest
        reports: lista de objetos DailyReport já consultados do banco
        current_prices: preços já baixados. Quando informado, evita um novo
            download por threshold (usado no precompute de vários scores).

    Returns:
        dict com summary, by_market e lista de trades individuais
    """
    recommendations, all_tickers = _build_recommendations(reports, min_score)

    if not recommendations:
        return {
            "trades": [],
            "summary": {"total": 0, "wins": 0, "win_rate": 0, "avg_return": 0},
        }

    logger.info(
        f"backtest: {len(recommendations)} recommendations, {len(all_tickers)} unique tickers"
    )

    if current_prices is None:
        current_prices = await fetch_current_prices(sorted(all_tickers))
    logger.info(
        f"backtest: using prices for {len(all_tickers & set(current_prices))} "
        f"of {len(all_tickers)} tickers"
    )

    trades, wins, total_return, filtered_out = _evaluate_trades(
        recommendations, current_prices
    )
    logger.info(
        f"backtest: {len(trades)} trades final, {filtered_out} filtered out by gain limits"
    )

    total = len(trades)
    by_market = _breakdown_by_market(trades)

    return {
        "summary": {
            "total": total,
            "wins": wins,
            "losses": sum(1 for t in trades if t["result"] == "loss"),
            "ties": sum(1 for t in trades if t["result"] == "empate"),
            "win_rate": round((wins / total) * 100, 2) if total else 0,
            "avg_return": round(total_return / total, 2) if total else 0,
            "period_days": days,
            "min_score": min_score,
        },
        "by_market": by_market,
        "trades": sorted(trades, key=lambda x: x["date"], reverse=True),
    }


async def fetch_current_prices(tickers: List[str]) -> Dict[str, float]:
    """Baixa os preços atuais via yfinance em lotes sequenciais de 50."""
    loop = asyncio.get_running_loop()

    async def _fetch_chunk(chunk: List[str]) -> Dict[str, float]:
        async with _FETCH_SEMAPHORE:
            for attempt in range(3):
                try:
                    batch = await loop.run_in_executor(
                        None,
                        lambda: yf.download(
                            chunk,
                            period="1mo",
                            interval="1d",
                            progress=False,
                            auto_adjust=True,
                        ),
                    )
                    if batch.empty:
                        logger.warning(
                            f"yfinance empty batch (attempt {attempt + 1}) "
                            f"for {chunk[:3]}..."
                        )
                        if attempt < 2:
                            await asyncio.sleep(2)
                        continue

                    prices: Dict[str, float] = {}
                    if isinstance(batch.columns, pd.MultiIndex):
                        if "Close" in batch.columns:
                            close_data = batch["Close"]
                            for t in chunk:
                                if t in close_data.columns:
                                    series = close_data[t].dropna()
                                    if not series.empty:
                                        prices[t] = float(series.iloc[-1])
                    else:
                        if "Close" in batch.columns:
                            series = batch["Close"].dropna()
                            if not series.empty:
                                prices[chunk[0]] = float(series.iloc[-1])
                        elif len(chunk) == 1 and not batch.empty:
                            col = (
                                chunk[0]
                                if chunk[0] in batch.columns
                                else batch.columns[0]
                            )
                            prices[chunk[0]] = float(batch[col].iloc[-1])
                    return prices

                except Exception as e:
                    logger.warning(
                        f"yfinance chunk failed (attempt {attempt + 1}) "
                        f"for {chunk[:3]}...: {e}"
                    )
                if attempt < 2:
                    await asyncio.sleep(2)
            return {}

    chunks = [tickers[i : i + 50] for i in range(0, len(tickers), 50)]
    results = await asyncio.gather(*[_fetch_chunk(c) for c in chunks])

    current_prices: Dict[str, float] = {}
    for r in results:
        current_prices.update(r)

    missing = sorted(set(tickers) - set(current_prices))
    if missing:
        logger.warning(
            f"backtest: sem preço para {len(missing)}/{len(tickers)} tickers: {missing}"
        )
    return current_prices


def _evaluate_trades(
    recommendations: List[Dict], current_prices: Dict[str, float]
) -> tuple[List[Dict], int, float, int]:
    """Avalia cada recomendação contra o preço atual. Retorna (trades, wins, total_return, filtered_out)."""
    trades: List[Dict] = []
    wins = 0
    total_return = 0.0
    filtered_out = 0

    for rec in recommendations:
        curr = current_prices.get(rec["ticker"])
        if curr is None:
            continue

        gain = ((curr - rec["entry_price"]) / rec["entry_price"]) * 100
        if rec["direction"] == "venda":
            gain = -gain

        # Filtra splits e delistings com ganhos irreais
        if gain < -50 or gain > 200:
            filtered_out += 1
            continue

        if gain > TIE_THRESHOLD_PCT:
            result = "win"
        elif gain < -TIE_THRESHOLD_PCT:
            result = "loss"
        else:
            result = "empate"
        wins += int(result == "win")
        total_return += gain
        trades.append(
            {
                "date": rec["date"],
                "ticker": rec["ticker"],
                "market": rec["market"],
                "score": rec["score"],
                "direction": rec["direction"],
                "entry_price": round(rec["entry_price"], 2),
                "current_price": round(curr, 2),
                "gain_pct": round(gain, 2),
                "result": result,
                "reason": rec["reason"],
            }
        )

    return trades, wins, total_return, filtered_out


def _breakdown_by_market(trades: List[Dict]) -> Dict[str, Any]:
    """Agrupa trades por mercado com métricas de performance."""
    market_map: Dict[str, Any] = {}
    for t in trades:
        mk = t["market"]
        if mk not in market_map:
            market_map[mk] = {"trades": [], "wins": 0, "losses": 0, "total_return": 0.0}
        market_map[mk]["trades"].append(t)
        market_map[mk]["wins"] += int(t["result"] == "win")
        market_map[mk]["losses"] += int(t["result"] == "loss")
        market_map[mk]["total_return"] += t["gain_pct"]

    by_market: Dict[str, Any] = {}
    for mk, m in market_map.items():
        n = len(m["trades"])
        by_market[mk] = {
            "total": n,
            "wins": m["wins"],
            "losses": m["losses"],
            "win_rate": round((m["wins"] / n) * 100, 2) if n else 0,
            "avg_return": round(m["total_return"] / n, 2) if n else 0,
            "trades": sorted(m["trades"], key=lambda x: x["date"], reverse=True),
        }
    return by_market
