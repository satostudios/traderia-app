"""
Agrega respostas das 4 IAs num consenso ponderado.
"""

import json
import logging
from typing import Dict, Any, List
from collections import Counter

logger = logging.getLogger(__name__)

SENTIMENTO_SCORE = {"otimista": 1, "neutro": 0, "pessimista": -1}
# Mercados principais: análise das IAs + Screener + Melhores ativos.
MARKETS = ["brasil", "eua", "alemanha", "inglaterra", "japao", "turquia"]
# Mercados extras: análise das IAs numa segunda rodada (prompt do mesmo tamanho),
# sem Screener nem Melhores ativos (não há lista de ações para eles).
EXTRA_MARKETS = ["franca", "hongkong", "india", "canada", "coreia", "australia"]
ALL_MARKETS = MARKETS + EXTRA_MARKETS


class ResponseAggregator:
    """Combina análises de múltiplas IAs num consenso."""

    def aggregate(self, ai_responses: Dict[str, Any]) -> Dict[str, Any]:
        """Gera análise de consenso a partir das respostas individuais."""
        
        valid_responses = {
            name: resp
            for name, resp in ai_responses.items()
            if resp.get("success") and "error" not in resp
        }
        
        if not valid_responses:
            return {"error": "Nenhuma IA retornou com sucesso"}
        
        logger.info(f"Agregando {len(valid_responses)} respostas válidas de {len(ai_responses)} IAs")
        
        # Pesos baseados no score de confiança de cada IA
        weights = {}
        for name, resp in valid_responses.items():
            weights[name] = max(1, resp.get("score_confianca", 50))
        
        total_weight = sum(weights.values())
        norm_weights  = {k: v / total_weight for k, v in weights.items()}
        
        consensus = {
            "sentimento_geral": self._aggregate_sentimento(valid_responses, norm_weights),
            "score_confianca":  self._aggregate_score(valid_responses, norm_weights),
            "mercados":         self._aggregate_markets(valid_responses, norm_weights),
            "volatilidade_global": self._aggregate_volatility(valid_responses),
            "recomendacoes_top3": self._aggregate_recommendations(valid_responses),
            "riscos_globais":   self._aggregate_risks(valid_responses),
            "resumo_executivo": self._generate_summary(valid_responses, norm_weights),
            "ia_agreement_pct": self._calculate_agreement(valid_responses),
            "ias_disponiveis":  list(valid_responses.keys()),
            "ias_com_erro":     [n for n in ai_responses if n not in valid_responses],
        }
        
        return consensus

    def _aggregate_sentimento(self, responses: Dict, weights: Dict) -> str:
        """Sentimento ponderado por peso."""
        score = sum(
            SENTIMENTO_SCORE.get(resp.get("sentimento_geral", "neutro"), 0) * weights.get(name, 0)
            for name, resp in responses.items()
        )
        if score > 0.2:
            return "otimista"
        elif score < -0.2:
            return "pessimista"
        return "neutro"

    def _aggregate_score(self, responses: Dict, weights: Dict) -> float:
        """Score de confiança ponderado."""
        return round(
            sum(
                resp.get("score_confianca", 50) * weights.get(name, 0)
                for name, resp in responses.items()
            ), 1
        )

    def _aggregate_markets(self, responses: Dict, weights: Dict) -> Dict:
        """Consolida análise por mercado."""
        market_consensus = {}
        
        for market in ALL_MARKETS:
            sentimentos = []
            score_pairs  = []   # (score, weight) — renormalizado abaixo (AUDIT-07)
            resumos     = []
            oportunidades = []
            riscos      = []
            
            for name, resp in responses.items():
                market_data = resp.get("mercados", {}).get(market, {})
                if not market_data:
                    continue
                
                w = weights.get(name, 0)
                sent = market_data.get("sentimento", "neutro")
                sentimentos.append((sent, w))
                score_pairs.append((market_data.get("score", 50), w))
                
                if market_data.get("resumo"):
                    resumos.append(market_data["resumo"])
                oportunidades.extend(market_data.get("oportunidades", [])[:2])
                riscos.extend(market_data.get("riscos", [])[:2])
            
            # Sentimento majoritário ponderado
            sent_score = sum(
                SENTIMENTO_SCORE.get(s, 0) * w
                for s, w in sentimentos
            )
            final_sent = "otimista" if sent_score > 0.2 else "pessimista" if sent_score < -0.2 else "neutro"
            
            # Score renormalizado pelo peso efetivo das IAs que responderam (AUDIT-07)
            # Evita diluição quando apenas algumas IAs têm dados para um mercado específico
            total_w = sum(w for _, w in score_pairs)
            final_score = round(
                sum(s * w for s, w in score_pairs) / total_w, 1
            ) if total_w > 0 else 0.0
            
            # Remove duplicatas
            unique_opp   = list(dict.fromkeys(oportunidades))[:3]
            unique_risks = list(dict.fromkeys(riscos))[:3]
            
            market_consensus[market] = {
                "sentimento":     final_sent,
                "score":          final_score,
                "resumo":         resumos[0] if resumos else "",
                "oportunidades":  unique_opp,
                "riscos":         unique_risks,
            }
        
        return market_consensus

    def _aggregate_recommendations(self, responses: Dict) -> List[Dict]:
        """Une recomendações de todas as IAs e prioriza por frequência."""
        all_recs = []
        for resp in responses.values():
            all_recs.extend(resp.get("recomendacoes_top3", []))
        
        ativo_count: Counter = Counter()
        ativo_details = {}
        
        for rec in all_recs:
            ativo = rec.get("ativo", "")
            if ativo:
                ativo_count[ativo] += 1
                ativo_details[ativo] = rec
        
        top3 = []
        for ativo, count in ativo_count.most_common(3):
            detail = ativo_details[ativo].copy()
            detail["mencoes_ias"] = count
            top3.append(detail)
        
        return top3

    def _aggregate_risks(self, responses: Dict) -> List[Dict]:
        """Agrega e deduplicanda riscos globais."""
        all_risks = []
        for resp in responses.values():
            all_risks.extend(resp.get("riscos_globais", []))
        
        seen = set()
        unique_risks = []
        for risk in all_risks:
            key = risk.get("risco", "")[:30].lower()
            if key not in seen:
                seen.add(key)
                unique_risks.append(risk)
        
        return unique_risks[:5]

    def _aggregate_volatility(self, responses: Dict) -> Dict:
        """Volatilidade global de consenso."""
        levels = [r.get("volatilidade_global", {}).get("nivel", "moderado") for r in responses.values()]
        most_common = Counter(levels).most_common(1)
        return {
            "nivel": most_common[0][0] if most_common else "moderado",
            "resumo": "Consenso calculado de múltiplas IAs",
        }

    def _generate_summary(self, responses: Dict, weights: Dict) -> str:
        """Pega o resumo executivo da IA com maior peso."""
        if not weights:
            return ""
        best_ia = max(weights, key=weights.get)
        return responses[best_ia].get("resumo_executivo", "Análise consolidada disponível.")

    def _calculate_agreement(self, responses: Dict) -> float:
        """% de concordância entre as IAs no sentimento geral."""
        sentimentos = [r.get("sentimento_geral") for r in responses.values() if r.get("sentimento_geral")]
        if not sentimentos:
            return 0.0
        most_common_count = Counter(sentimentos).most_common(1)[0][1]
        return round((most_common_count / len(sentimentos)) * 100, 1)
