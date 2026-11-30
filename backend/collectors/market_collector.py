"""
Coleta de dados de mercado com controle de concorrência.
Previne erros de 'database is locked' no cache do yfinance.
"""

import asyncio
import pandas as pd
import yfinance as yf
from datetime import datetime, timedelta
from typing import Dict, Any
import pytz
import logging

logger = logging.getLogger(__name__)

CHART_SESSIONS = 90  # pregões enviados ao painel para o gráfico

MARKET_CONFIG = {
    "brasil": {"timezone": "America/Sao_Paulo", "indices": {"ibovespa": "^BVSP", "dolar_brl": "BRL=X"}},
    "eua": {"timezone": "America/New_York", "indices": {"sp500": "^GSPC", "nasdaq": "^IXIC", "vix": "^VIX"}},
    "alemanha": {"timezone": "Europe/Berlin", "indices": {"dax": "^GDAXI"}},
    "inglaterra": {"timezone": "Europe/London", "indices": {"ftse100": "^FTSE"}},
    "japao": {"timezone": "Asia/Tokyo", "indices": {"nikkei225": "^N225"}},
    "turquia": {"timezone": "Europe/Istanbul", "indices": {"bist100": "XU100.IS"}},
    # Mercados extras: entram em preços, volatilidade, gráficos e notícias.
    # A análise das IAs, o screener e os melhores ativos seguem com os 6 acima.
    "franca": {"timezone": "Europe/Paris", "indices": {"cac40": "^FCHI"}},
    "hongkong": {"timezone": "Asia/Hong_Kong", "indices": {"hangseng": "^HSI"}},
    "india": {"timezone": "Asia/Kolkata", "indices": {"nifty50": "^NSEI", "usd_inr": "INR=X"}},
    "canada": {"timezone": "America/Toronto", "indices": {"tsx": "^GSPTSE", "usd_cad": "CAD=X"}},
    "coreia": {"timezone": "Asia/Seoul", "indices": {"kospi": "^KS11", "usd_krw": "KRW=X"}},
    "australia": {"timezone": "Australia/Sydney", "indices": {"asx200": "^AXJO", "aud_usd": "AUDUSD=X"}},
}

class MarketCollector:
    def __init__(self):
        # 150 dias corridos ≈ 100 pregões: cobre os 90 do gráfico e o MACD (26+9)
        self.lookback_days = 150
        # Semáforo para limitar acesso simultâneo ao cache do yfinance (SQLite)
        self.semaphore = asyncio.Semaphore(3)

    async def collect_all_markets(self) -> Dict[str, Any]:
        """Coleta mercados respeitando o limite de concorrência."""
        logger.info("Iniciando coleta controlada dos mercados...")
        tasks = [self._collect_with_semaphore(k, v) for k, v in MARKET_CONFIG.items()]
        results = await asyncio.gather(*tasks)
        return {k: r for k, r in zip(MARKET_CONFIG.keys(), results)}

    async def _collect_with_semaphore(self, market_key: str, config: dict) -> Dict[str, Any]:
        async with self.semaphore:
            return await self._collect_market(market_key, config)

    async def _collect_market(self, market_key: str, config: dict) -> Dict[str, Any]:
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._fetch_market_data, market_key, config)

    def _fetch_market_data(self, market_key: str, config: dict) -> Dict[str, Any]:
        import time

        def _fetch_with_retry(ticker_str: str, max_retries: int = 2):
            """Retry yfinance history for transient DNS/network failures (guce.yahoo.com)."""
            last_exc = None
            for attempt in range(max_retries + 1):
                try:
                    t = yf.Ticker(ticker_str)
                    hist = t.history(start=start_date.strftime("%Y-%m-%d"), interval="1d", auto_adjust=True)
                    # yfinance logs DNS errors but returns empty; treat empty as retryable if it's DNS-like
                    if hist.empty and attempt < max_retries:
                        # Check if this looks like a transient failure (no data vs truly empty)
                        logger.warning(f"[{market_key}] {ticker_str} empty (attempt {attempt+1}/{max_retries+1}) — retrying")
                        time.sleep(1 + attempt * 2)
                        continue
                    return hist
                except Exception as e:
                    last_exc = e
                    # Retry only on transient network/DNS errors
                    is_transient = any(k in str(e).lower() for k in ("could not resolve", "name or service", "timeout", "temporarily", "connection"))
                    if is_transient and attempt < max_retries:
                        logger.warning(f"[{market_key}] {ticker_str} transient error (attempt {attempt+1}): {e} — retrying")
                        time.sleep(1 + attempt * 2)
                        continue
                    raise
            if last_exc:
                raise last_exc
            return hist

        tz = pytz.timezone(config["timezone"])
        end_date = datetime.now(tz)
        start_date = end_date - timedelta(days=self.lookback_days)

        indices_data = {}
        for index_name, ticker in config["indices"].items():
            try:
                hist = _fetch_with_retry(ticker)
                if hist.empty:
                    logger.warning(f"[{market_key}] {ticker} sem dados (hist vazio após retries)")
                    indices_data[index_name] = {"error": "Sem dados (hist vazio) — possível delistado ou falha temporária de rede"}
                    continue
                ohlcv = hist[["Open", "High", "Low", "Close", "Volume"]].dropna()
                if len(ohlcv) < 2:
                    indices_data[index_name] = {"error": "Histórico insuficiente"}
                    continue

                last = ohlcv.iloc[-1]
                prev = ohlcv.iloc[-2]

                indices_data[index_name] = {
                    "current": round(float(last["Close"]), 2),
                    "open": round(float(last["Open"]), 2),
                    "high": round(float(last["High"]), 2),
                    "low": round(float(last["Low"]), 2),
                    "volume": int(last["Volume"]) if "Volume" in last and pd.notna(last["Volume"]) else 0,
                    "change_pct": round(((float(last["Close"])/float(prev["Close"]))-1)*100, 2) if float(prev["Close"])!=0 else 0,
                    "history": ohlcv.to_dict("records")[-20:],
                    # Só para os gráficos do painel (velas, médias, volume, MACD).
                    # Separado de "history" para não mudar a volatilidade nem o
                    # prompt das IAs; chaves curtas para o relatório não inchar.
                    "chart": [
                        {"d": idx.strftime("%Y-%m-%d"), "o": round(float(r["Open"]), 2), "h": round(float(r["High"]), 2),
                         "l": round(float(r["Low"]), 2), "c": round(float(r["Close"]), 2),
                         "v": int(r["Volume"]) if pd.notna(r["Volume"]) else 0}
                        for idx, r in ohlcv.tail(CHART_SESSIONS).iterrows()
                    ],
                }
            except Exception as e:
                logger.warning(f"[{market_key}] {ticker} falhou: {e}")
                indices_data[index_name] = {"error": str(e)[:300]}

        return {"market_key": market_key, "name": market_key.upper(), "indices": indices_data}
