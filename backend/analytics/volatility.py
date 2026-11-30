"""
Cálculos quantitativos de volatilidade para os 6 mercados.
Métricas: ATR · Desvio padrão · Bollinger Bands · VIX-like score
"""

import numpy as np
import pandas as pd
from typing import Dict, Any, List, Optional
import logging

logger = logging.getLogger(__name__)


def risk_fields(annual_pct: float) -> Dict[str, Any]:
    """Índice de medo, nível e cor de risco a partir da volatilidade anual (%).

    É a mesma regra do cálculo diário (VolatilityEngine), usada também para os
    dias simulados, que gravam a volatilidade mas não esses três campos.
    """
    engine = VolatilityEngine()
    fear = engine._calculate_fear_score(float(annual_pct))
    level = engine._classify_risk(fear)
    return {"fear_score": round(fear, 1), "risk_level": level, "risk_color": engine._risk_color(level)}


class VolatilityEngine:
    """Calcula métricas de volatilidade para um mercado."""

    def calculate_all(self, market_data: Dict[str, Any]) -> Dict[str, Any]:
        """Processa volatilidade para todos os 6 mercados."""
        volatility_report = {}
        
        for market_key, data in market_data.items():
            if "error" in data:
                volatility_report[market_key] = {"error": data["error"]}
                continue
            
            try:
                vol = self._calculate_market_volatility(data)
                volatility_report[market_key] = vol
            except Exception as e:
                logger.error(f"Erro de volatilidade em {market_key}: {e}")
                volatility_report[market_key] = {"error": str(e)}
        
        return volatility_report

    def _calculate_market_volatility(self, data: Dict) -> Dict[str, Any]:
        """Calcula métricas de volatilidade para um mercado."""
        indices = data.get("indices", {})
        
        # Encontra o índice benchmark
        benchmark_key = None
        # Lista de benchmarks prioritários por mercado
        benchmarks = ["ibovespa", "sp500", "dax", "ftse100", "nikkei225", "bist100",
                      "cac40", "hangseng", "nifty50", "tsx", "kospi", "asx200"]
        for key in benchmarks:
            if key in indices and "history" in indices.get(key, {}):
                benchmark_key = key
                break
        
        if not benchmark_key:
            # Pega o primeiro índice que tiver histórico se o benchmark não for encontrado
            for key, val in indices.items():
                if isinstance(val, dict) and "history" in val:
                    benchmark_key = key
                    break
        
        if not benchmark_key:
            return {"error": "Nenhum histórico de índice encontrado para este mercado"}
        
        benchmark = indices[benchmark_key]
        history = benchmark.get("history", [])
        
        if len(history) < 5:
            return {"error": f"Histórico insuficiente ({len(history)} dias)"}
        
        if isinstance(history[0], dict):
            closes = np.array([h["Close"] for h in history])
        else:
            closes = np.array(history)
        
        prices = closes
        
        # Retornos diários
        returns = np.diff(prices) / prices[:-1]
        
        # 1. Volatilidade histórica (desvio padrão anualizado)
        hist_vol_daily = float(np.std(returns))
        hist_vol_annual = hist_vol_daily * np.sqrt(252) * 100  # %
        
        # 2. ATR (Average True Range) — últimos 14 dias (aproximado)
        atr = self._calculate_atr(benchmark)
        
        # 3. Bandas de Bollinger (20 dias)
        bollinger = self._calculate_bollinger(prices)
        
        # 4. Fear score (0-100) — proxy de volatilidade histórica normalizada
        fear_score = self._calculate_fear_score(hist_vol_annual)
        
        # 5. Nível de risco classificado — derivado do fear score para que o
        # card nunca mostre "medo 99" e "risco moderado" ao mesmo tempo
        risk_level = self._classify_risk(fear_score)
        
        # 6. Retornos acumulados
        returns_summary = {
            "daily": round(float(returns[-1]) * 100, 2) if len(returns) > 0 else 0,
            "weekly": round(float((prices[-1] / prices[-5] - 1) * 100), 2) if len(prices) >= 5 else 0,
            "monthly": round(float((prices[-1] / prices[0] - 1) * 100), 2),
        }
        
        return {
            "market": data["name"],
            "benchmark": benchmark_key,
            "current_price": benchmark.get("current"),
            "change_pct": benchmark.get("change_pct"),
            "volatility": {
                "daily_pct": round(hist_vol_daily * 100, 3),
                "annual_pct": round(hist_vol_annual, 2),
                "atr": atr,
                "bollinger": bollinger,
                "fear_score": round(fear_score, 1),
                "risk_level": risk_level,
                "risk_color": self._risk_color(risk_level),
            },
            "returns": returns_summary,
            "analysis_period_days": len(prices),
        }

    def _calculate_atr(self, index_data: Dict, period: int = 14) -> Dict[str, Any]:
        """Average True Range — mede volatilidade intraday usando dados OHLC reais."""
        try:
            hist = index_data.get("history", [])
            if len(hist) < 2:
                return {}
            
            if isinstance(hist[0], dict):
                highs = np.array([h["High"] for h in hist])
                lows = np.array([h["Low"] for h in hist])
                closes = np.array([h["Close"] for h in hist])
                current_close = closes[-1]
            else:
                closes = np.array(hist)
                highs = closes * 1.005
                lows = closes * 0.995
                current_close = closes[-1]
            
            tr = np.maximum(
                highs[1:] - lows[1:],
                np.maximum(
                    np.abs(highs[1:] - closes[:-1]),
                    np.abs(lows[1:]  - closes[:-1])
                )
            )
            
            calc_period = min(len(tr), period)
            atr_value = float(np.mean(tr[-calc_period:]))
            atr_pct   = round((atr_value / current_close) * 100, 3)
            
            return {
                "value": round(atr_value, 2),
                "pct": atr_pct,
                "period": calc_period,
                "interpretation": "alto" if atr_pct > 2 else "moderado" if atr_pct > 1 else "baixo",
            }
        except Exception:
            return {}

    def _calculate_bollinger(self, prices: np.ndarray, period: int = 20) -> Dict[str, Any]:
        """Bandas de Bollinger para identificar extremos."""
        calc_period = min(len(prices), period)
        recent = prices[-calc_period:]
        ma      = float(np.mean(recent))
        std     = float(np.std(recent))
        upper   = ma + 2 * std
        lower   = ma - 2 * std
        current = float(prices[-1])
        
        # %B: posição dentro das bandas (0 = lower, 1 = upper)
        percent_b = (current - lower) / (upper - lower) if (upper - lower) != 0 else 0.5
        
        bandwidth = round(((upper - lower) / ma) * 100, 2) if ma != 0 else 0
        
        return {
            "upper": round(upper, 2),
            "middle": round(ma, 2),
            "lower": round(lower, 2),
            "current": round(current, 2),
            "percent_b": round(percent_b, 3),
            "bandwidth_pct": bandwidth,
            "signal": self._bollinger_signal(percent_b, bandwidth),
        }

    def _bollinger_signal(self, percent_b: float, bandwidth: float) -> str:
        """Interpreta posição nas Bollinger Bands."""
        if percent_b > 0.95:
            return "sobrecomprado"
        elif percent_b < 0.05:
            return "sobrevendido"
        elif bandwidth > 5:
            return "alta_volatilidade"
        elif bandwidth < 2:
            return "compressão_bollinger"
        else:
            return "neutro"

    def _calculate_fear_score(self, annual_vol: float) -> float:
        """Score de medo normalizado 0-100 baseado na volatilidade histórica anualizada.
        
        Não é VIX (que requer preços de opções), mas um proxy útil para mercados
        sem opções líquidas. Referência: S&P 500 vol média histórica ~20% ao ano.
        """
        base_vol = 20.0
        return min(100, (annual_vol / base_vol) * 50)

    def _classify_risk(self, fear_score: float) -> str:
        """Classifica o risco em 5 faixas iguais do fear score (0-100).

        Antes usava a volatilidade com limites 15/25/40/60%, enquanto o fear
        score satura em 40% — um mercado com fear 99 aparecia como "moderado".
        Faixas: >80 muito alto (vol > 32%), >60 alto (> 24%), >40 moderado
        (> 16%), >20 baixo (> 8%). Coerente com a regra do prompt do
        orchestrator (fear_score > 70 → volatilidade alta).
        """
        if fear_score > 80:
            return "muito_alto"
        elif fear_score > 60:
            return "alto"
        elif fear_score > 40:
            return "moderado"
        elif fear_score > 20:
            return "baixo"
        else:
            return "muito_baixo"

    def _risk_color(self, risk_level: str) -> str:
        """Retorna cor hexadecimal para o nível de risco."""
        colors = {
            "muito_alto": "#E24B4A",
            "alto":       "#EF9F27",
            "moderado":   "#F9CB42",
            "baixo":      "#1D9E75",
            "muito_baixo":"#0F6E56",
        }
        return colors.get(risk_level, "#888780")
